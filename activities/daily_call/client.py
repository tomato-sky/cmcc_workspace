"""APP打电话领话费 · 活动页数据源。

页面事实（抓包取证见 PROTOCOL.md）：
  - `userInfo` 下发 `homeBtnStatus / todayStr / fiveDays[]`，整月一次给全；
  - 未打卡格 `dayStr / finishStatus / rewardStatus` 均为 null，但 `desc` 已定，
    所以**奖品名称打卡前就能显示**；阶梯档由 num 钉死（第 3/8/14/23 天）；
  - 打卡链路：参与确认（`actJoinConfirm`）→ APP 原生拨号时间确认（`52024` `lastCall`）
    → 活动页对账（`getNativeInfo` + 轮询 `userInfo`）；
  - 领到今日奖励 = 今日已参与。

鉴权统一走账号管理的保活凭据（见 auth.py），活动包不自建登录。
"""
from calendar import monthrange
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import logging
import re
import time

from workspace.accounts.login import AppLoginError, AppLoginSession
from workspace.feature_runtime import feature_running

from .auth import API, ENTRY, ActivityAuthError, authorized, snapshot_of
from .core import CATALOG, GEAR_DAYS, Cell, ClaimStatus, UserInfo

SHANGHAI = timezone(timedelta(hours=8))
MONTH_FMT = '%Y-%m'
DAY_FMT = '%Y-%m-%d'
STAMP_FMT = '%Y/%m/%d %H:%M:%S'
LAST_CALL_PATH = '/biz-orange/DN/call/cson/appinfo/lastCall'
APP_AUTH_CODES = frozenset({'400007', '400009', '410000', '420000'})
DEFAULT_RECONCILE_DELAYS = (2.0, 3.0, 3.0, 4.0)
_PHONE_MASK = re.compile(r'(?<!\d)(1[3-9]\d)\d{4}(\d{4})(?!\d)')

DEFAULT_CAMPAIGN = {
    'title': 'APP打电话领话费',
    'start_at': '2026-12-01T00:00:00+08:00',
    'end_at': '2026-12-31T23:59:59+08:00',
    'rules_text': '活动期间每日用中国移动 APP 通话页拨打一次电话即可领取当日话费券；'
                  '当日任务当日有效，不累积。阶梯日（第 3/8/14/23 天）为加码券，'
                  '奖品名称以活动页日历当天显示为准。',
}
DEFAULT_STATE = {'months': {}, 'signed': '', 'last': {}}
HEADERS = {'Content-Type': 'application/json;charset=UTF-8', 'login-check': '1',
           'Referer': ENTRY, 'Origin': 'https://wx.10086.cn'}


class DailyCallError(Exception):
    def __init__(self, message, code='DAILY_CALL_ERROR', status=502, *, uncertain=False):
        super().__init__(message)
        self.code, self.status, self.uncertain = str(code), status, uncertain


def campaign_config(**kwargs):
    """活动页没有可拉的公开配置，沿用已确认的活动期限。"""
    return deepcopy(DEFAULT_CAMPAIGN)


def _desc(num, row):
    """未打卡格子的 desc 也可能缺省，按阶梯日补默认值。"""
    value = row.get('desc') or row.get('prizeDesc')
    return value if value in CATALOG else GEAR_DAYS.get(num, 'daily')


def parse_user(payload, now):
    """把 userInfo 的 data 解析成 core.UserInfo（页面即事实）。"""
    data = (payload or {}).get('data') if isinstance(payload, dict) else None
    data = data if isinstance(data, dict) else {}
    rows = data.get('fiveDays') or data.get('five_days') or []
    cells = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        try:
            num = int(row.get('num'))
        except (TypeError, ValueError):
            continue
        cells.append(Cell(num=num, desc=_desc(num, row),
                          day_str=row.get('dayStr') or None,
                          finish_status=_text(row.get('finishStatus')),
                          reward_status=_text(row.get('rewardStatus'))))
    return UserInfo(str(data.get('todayStr') or now.strftime('%Y%m%d')),
                    _text(data.get('homeBtnStatus')) or '3',
                    _text(data.get('joinStatus')) or '0', cells)


def _text(value):
    return None if value is None or value == '' else str(value)


def calendar_of(state, month, now, info=None):
    """整月日历：页面 fiveDays 优先，缺失天数按阶梯档补全，不因「今天」截断。"""
    if not isinstance(month, str) or len(month) != 7:
        month = now.strftime(MONTH_FMT)
    current = now.strftime(MONTH_FMT)
    month = min(month, current)
    recorded = (state or {}).get('months', {}).get(month) or {}
    # 页面 todayStr 是 YYYYMMDD，界面月份是 YYYY-MM，先对齐口径
    page_month = f'{info.month[:4]}-{info.month[4:]}' if info is not None and len(info.month) == 6 else None
    limit = monthrange(int(month[:4]), int(month[5:]))[1]
    cells = {}
    if page_month == month:
        for cell in info.calendar:
            cells[str(cell.num)] = _cell_view(info, cell, recorded.get(str(cell.num)) or {})
    for day in range(1, limit + 1):
        key = str(day)
        if key in cells:
            continue
        saved = recorded.get(key) or {}
        cells[key] = {'day': day, 'date': f'{month}-{day:02d}',
                      'prize': saved.get('prize') or _prize_name(day),
                      'state': saved.get('state') or '未获得',
                      'at': saved.get('at', '')}
    return cells


def _cell_view(info, cell, saved=None):
    """页面状态优先；页面未下发的已领记录沿用本地落库，避免历史奖励丢失。"""
    official = {'1': '已获得', '3': '已抢光'}.get(cell.reward_status) if cell.checked_in else None
    state = official or (saved or {}).get('state') or '未获得'
    return {'day': cell.num, 'date': f'{info.month[:4]}-{info.month[4:]}-{cell.num:02d}',
            'prize': cell.prize_name,
            'state': state,
            'at': (saved or {}).get('at', '') if state == '已获得' else ''}


def _prize_name(day):
    return CATALOG[GEAR_DAYS.get(day, 'daily')][0]


def ledger_of(state, now, info=None):
    """逐日记录，倒序：给「记录」弹窗用。"""
    current = now.strftime(MONTH_FMT)
    rows = [{'date': view['date'], 'prize': view['prize'], 'state': view['state'], 'at': view['at']}
            for view in calendar_of(state, current, now, info).values() if view['state'] == '已获得']
    for month in sorted((state or {}).get('months', {}), reverse=True):
        if month == current:
            continue
        rows += [{'date': cell['date'], 'prize': cell['prize'], 'state': '已获得', 'at': cell['at']}
                 for cell in (state['months'][month] or {}).values()]
    return rows


class PageStore:
    """调度器持有的持久状态：每月已完成情况 + 最近结果。"""

    def __init__(self, scheduler, login_id):
        self.scheduler, self.login_id = scheduler, login_id
        self._fallback = {}

    def load(self):
        saved = self.scheduler.page_state(self.login_id) if self.scheduler is not None else self._fallback
        return {**deepcopy(DEFAULT_STATE), **deepcopy(saved)}

    def save(self, state):
        if self.scheduler is not None:
            self.scheduler.save_page_state(self.login_id, state)
        else:
            self._fallback = deepcopy(state)


class DailyCallClient:
    def __init__(
        self,
        provider,
        store=None,
        *,
        credential_cache=None,
        session_factory=None,
        app_factory=AppLoginSession.from_credentials,
        app_session_recover=None,
        reconcile_delays=DEFAULT_RECONCILE_DELAYS,
        sleep=None,
        now=None,
    ):
        self.provider, self.store, self.cache = provider, store or PageStore(None, ''), credential_cache
        self.session_factory = session_factory
        self.app_factory = app_factory or AppLoginSession.from_credentials
        self.app_session_recover = app_session_recover
        self.reconcile_delays = tuple(float(delay) for delay in reconcile_delays)
        self._sleep = sleep
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.session, self.context = None, None

    # ---------------------------------------------------------- 生命周期
    def connect(self):
        self.context = authorized(self.provider, self.cache, factory=self.session_factory)
        try:
            self.session = self.context.__enter__()
        except ActivityAuthError as error:
            raise DailyCallError(str(error), error.code, error.status) from error
        return self

    def close(self):
        if self.context is not None:
            self.context.__exit__(None, None, None)
            self.context = self.session = None

    # ---------------------------------------------------------- 接口
    def _parse_activity_response(self, response, *, recover, retry):
        if response.status_code == 401 and recover and self.cache is not None:
            try:
                self.cache.recover(self.session)      # 保活令牌过期：用同一账号凭据再换一次
                return retry()
            except Exception as error:
                raise DailyCallError('活动登录已失效，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401) from error
        if response.status_code != 200:
            raise DailyCallError(f'活动页接口 HTTP {response.status_code}，请稍后重试。', 'UPSTREAM_HTTP')
        try:
            value = response.json()
        except ValueError as error:
            raise DailyCallError('活动页响应格式异常。', 'UPSTREAM_FORMAT') from error
        if not isinstance(value, dict):
            raise DailyCallError('活动页响应格式异常。', 'UPSTREAM_FORMAT')
        code = str(value.get('code'))
        if code in ('0', '200', 'SUCCESS', '000000'):
            return value
        message = str(value.get('msg') or '活动页暂未允许此操作')[:200]
        if code in ('GOTO_LOGIN', '401', 'APP_LOGIN_REQUIRED'):
            raise DailyCallError('活动登录已失效，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401)
        if code in ('-800', '429', '8053') or '频繁' in message:
            raise DailyCallError(message, 'RATE_LIMITED', 429)
        raise DailyCallError(message, code, 409)

    def _call(self, endpoint, body=None, *, recover=True):
        try:
            response = self.session.post(API + endpoint, headers=HEADERS, json=body or {},
                                         timeout=(8, 15), allow_redirects=False)
        except Exception as error:
            raise DailyCallError('连接活动页失败，请稍后重试。', 'UPSTREAM_NETWORK') from error
        return self._parse_activity_response(
            response, recover=recover, retry=lambda: self._call(endpoint, body, recover=False),
        )

    def _get(self, endpoint, *, recover=True):
        try:
            response = self.session.get(API + endpoint, headers=HEADERS,
                                        timeout=(8, 15), allow_redirects=False)
        except Exception as error:
            raise DailyCallError('连接活动页失败，请稍后重试。', 'UPSTREAM_NETWORK') from error
        return self._parse_activity_response(
            response, recover=recover, retry=lambda: self._get(endpoint, recover=False),
        )

    def user(self):
        return parse_user(self._call('userInfo'), self.now())

    def native_info(self):
        data = self._get('getNativeInfo').get('data')
        return data if isinstance(data, dict) else {}

    def report_last_call(self):
        """调用 APP 52024 lastCall 接口上报拨号器使用时间。"""
        try:
            snapshot = snapshot_of(self.provider)
        except ActivityAuthError as error:
            raise DailyCallError(str(error), error.code, error.status) from error

        for attempt in range(2):
            flow = self.app_factory(snapshot)
            try:
                # HAR 导入的账号没有 APP 设备凭据（xk 为 null），APP 网关会 403(90003)，
                # 先走一次 startInit 拿到 ssv/xk 再调 lastCall。
                if not getattr(flow, 'xk', None) or flow.xk == 'null':
                    flow.initialize()
                _, value, _ = flow.call(LAST_CALL_PATH, {'cellNum': snapshot['phone']})
            except AppLoginError as error:
                logging.getLogger('daily_call').warning('lastCall 调用失败: %r', error)
                _resp = getattr(error, 'response', None)
                if _resp is not None:
                    logging.getLogger('daily_call').warning('lastCall 响应详情: status=%s headers=%s body=%s',
                        getattr(_resp, 'status_code', None), dict(getattr(_resp, 'headers', {}) or {}),
                        (getattr(_resp, 'text', '') or '')[:300])
                raise DailyCallError('连接官方 APP 拨号确认服务失败，请稍后重试。', 'LAST_CALL_NETWORK', 502) from error
            if not isinstance(value, dict):
                raise DailyCallError('官方 APP 拨号确认响应格式异常。', 'LAST_CALL_FORMAT', 502)
            code = str(value.get('retCode', 'unknown'))
            if code == '000000':
                body = value.get('rspBody')
                if body is None or body == '':
                    return {}
                if isinstance(body, str):
                    try:
                        body = json.loads(body)
                    except ValueError:
                        return {}
                return body if isinstance(body, dict) else {}
            if code in APP_AUTH_CODES:
                if attempt == 0 and self.app_session_recover is not None:
                    try:
                        self.app_session_recover(snapshot)
                        snapshot = snapshot_of(self.provider)
                    except (AppLoginError, ActivityAuthError) as error:
                        raise DailyCallError('APP 会话需要恢复，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401) from error
                    continue
                raise DailyCallError('APP 会话需要恢复，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401)
            desc = _mask_phone(value.get('retDesc') or '请稍后再试。')[:200]
            if code in ('-800', '8053') or '频繁' in desc:
                raise DailyCallError('官方提示请求频繁，请稍后再试。', 'RATE_LIMITED', 429)
            safe_code = code if re.fullmatch(r'[A-Za-z0-9_-]{1,32}', code) else 'unknown'
            raise DailyCallError(f'APP 拨号确认未通过（{safe_code}）：{desc}', f'LAST_CALL_{safe_code}', 502)

        raise DailyCallError('APP 会话需要恢复，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401)

    # ---------------------------------------------------------- 读页面
    def months(self, state=None):
        state = state if state is not None else self.store.load()
        return sorted({self.now().strftime(MONTH_FMT), *state.get('months', {})}, reverse=True)

    def _build_observation(self, info):
        now = self.now()
        state = self._sync(info)
        cells = calendar_of(state, now.strftime(MONTH_FMT), now, info)
        at = {view['date']: view['at'] for view in cells.values() if view['at']}
        prizes = [{'name': view['prize'], 'status': view['state'], 'received_at': at.get(view['date'], '')}
                  for view in sorted(cells.values(), key=lambda item: item['date'], reverse=True)
                  if view['state'] == '已获得']
        today = info.today_record()
        finished = bool(today and today.checked_in)          # 任务做完（服务端已计次）
        issued = bool(today and today.claim_status is ClaimStatus.ISSUED)   # 真的领到券
        return {'date': now.strftime(DAY_FMT), 'month': now.strftime(MONTH_FMT),
                'signed': issued, 'finished': finished,
                'prize_state': today.claim_status.value if finished else '',
                'remaining': 0 if finished else 1, 'eligible': True, 'button': info.button.value,
                'join_status': info.join_status, 'today_str': info.today_str, 'prizes': prizes,
                'months': self.months(state), 'calendar': cells}

    def observe(self):
        return self._build_observation(self.user())

    def _sync(self, info):
        """把页面上已到账的格子落到本地记录（页面只有状态，没有秒级时间）。"""
        state = self.store.load()
        month, now, today = info.month, self.now(), self.now().strftime(DAY_FMT)
        changed = False
        for cell in info.calendar:
            if cell.claim_status is not ClaimStatus.ISSUED:
                continue
            date = f'{month[:4]}-{month[4:]}-{cell.num:02d}'
            bucket = state['months'].setdefault(_month(date), {})
            if str(cell.num) not in bucket:
                # 当天用首次观测时间；历史天只知道日期，落在当日零点，避免把所有旧奖品算进今天
                stamp = now.strftime(STAMP_FMT) if date == today else date.replace('-', '/') + ' 00:00:00'
                bucket[str(cell.num)] = {'day': cell.num, 'date': date, 'prize': cell.prize_name,
                                         'state': '已获得', 'at': stamp}
                changed = True
        if changed:
            self.store.save(state)
        return state

    def _wait(self, seconds):
        if seconds <= 0:
            return feature_running()
        if self._sleep is not None:
            self._sleep(seconds)
            return feature_running()
        deadline = time.monotonic() + seconds
        while True:
            if not feature_running():
                return False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True
            time.sleep(min(0.2, remaining))

    # ---------------------------------------------------------- 走今日任务
    def signin(self):
        """参与确认 → 上报 lastCall → 活动页对账（getNativeInfo + userInfo）。"""
        info = self.user()
        today = info.today_record()
        if today and today.claim_status is ClaimStatus.ISSUED:
            raise DailyCallError('今日已参与，无需重复打卡。', 'DUPLICATE', 409)
        if today and today.checked_in:
            self._sync(info)
            raise DailyCallError('今日任务已完成，但奖品已抢光，无法再领取。', 'PRIZE_MISSED', 409)
        if info.join_status != '1':
            self._call('actJoinConfirm', {'todayStr': info.today_str})
            info = self.user()
            if info.join_status != '1':
                raise DailyCallError('活动参与未确认，今日未参与。', 'JOIN_FAILED', 409)
            today = info.today_record()
            if today and today.claim_status is ClaimStatus.ISSUED:
                return self._build_observation(info)
            if today and today.checked_in:
                self._sync(info)
                raise DailyCallError('今日任务已完成，但奖品已抢光，无法再领取。', 'PRIZE_MISSED', 409)

        self.report_last_call()

        for delay in (0.0, *self.reconcile_delays):
            if delay > 0 and not self._wait(delay):
                raise DailyCallError('功能已停止，本次不再执行。', 'STOPPED', 409)
            try:
                self.native_info()
            except DailyCallError as error:
                if error.status == 401:
                    raise
            info = self.user()
            today = info.today_record()
            if today and today.claim_status is ClaimStatus.ISSUED:
                return self._build_observation(info)
            if today and today.checked_in:
                self._sync(info)
                raise DailyCallError('今日任务已完成，但奖品已抢光，无法再领取。', 'PRIZE_MISSED', 409)

        self._sync(info)
        raise DailyCallError('已上报 APP 拨号确认，活动页暂未完成对账结算；请稍后点击「查询」或等待自动复查。',
                             'DIAL_REQUIRED', 409)


def _mask_phone(value):
    return _PHONE_MASK.sub(r'\1****\2', str(value if value is not None else ''))


def _month(date):
    return date[:7]
