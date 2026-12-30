"""全球通补签 client.

Reuses the Star Day session cache (same qqt realm, same access_token) and
only submits make-up sign-ins for dates the server explicitly marks
``reSign=true`` with a task id.  Today's sign-in belongs to Star Day and is
never submitted here.
"""
from contextlib import contextmanager
from datetime import datetime
import re

from activities.activity_common.base import ActivityError
from features.checkin.client import CheckinError
from features.star_day.auth import StarDayAuthError, star_day_session
from features.star_day.client import BASE, TIERS
from recharge.cmcc import SHANGHAI
from workspace.feature_runtime import feature_running
from workspace.http_transport import RequestException

SPEC = {
    'id': 'qqt-sign', 'title': '全球通补签', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '补签可补日期'},
    'default_enabled': True, 'start_time': '08:15', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '复用星动日全球通会话；今日签到由星动日负责，本模块只补签官方明确开放的日期。',
    'extra_settings': {'max_resign': ('int', 3, '单次最多补签天数（上限3）')},
}


def _truthy(value):
    return value is True or value == 1 or str(value).lower() in ('true', '1', 'yes')


def _day_number(row):
    for key in ('dayNum', 'day', 'signDay'):
        value = row.get(key)
        if type(value) is int and 1 <= value <= 31:
            return value
        if isinstance(value, str) and re.fullmatch(r'\d{1,2}', value):
            number = int(value)
            if 1 <= number <= 31:
                return number
    for key in ('signDate', 'date', 'sign_date'):
        value = str(row.get(key) or '')
        match = re.search(r'(\d{4})[-/]?(\d{2})[-/]?(\d{2})', value)
        if match:
            return int(match.group(3))
    return None


def _task_id(row):
    task = row.get('task')
    if isinstance(task, dict):
        value = task.get('taskId') or task.get('id')
    else:
        value = row.get('taskId')
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'\d{1,20}', value):
        return int(value)
    return None


class QqtSignClient:
    def __init__(self, context, *, session_opener=None, now=None):
        self.context = context
        self.session_opener = session_opener
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.client = None
        self._stack = None
        self._state = None

    def _provider(self):
        snapshot = self.context.provider()
        if not isinstance(snapshot, dict):
            return snapshot
        return {**snapshot, 'id': self.context.login_id,
                'status': snapshot.get('status') or 'active'}

    @contextmanager
    def connect(self):
        if self.session_opener is not None:
            opener = self.session_opener()
        else:
            app = self.context.app
            scheduler = app.extensions.get('star_day_scheduler') if app else None
            if scheduler is None or not hasattr(scheduler, 'sessions'):
                raise ActivityError('星动日全球通会话尚未初始化，请稍后重试。',
                                    'STAR_DAY_SESSION_UNAVAILABLE', 503)
            # Star Day owns credential preparation; background make-up work
            # must never convert an APP login on its own.
            opener = star_day_session(self._provider, cache=scheduler.sessions,
                                      allow_login=False)
        try:
            with opener as opened:
                self.client = opened[0] if isinstance(opened, tuple) else opened
                yield self
        except StarDayAuthError as error:
            raise ActivityError(str(error), error.code, error.status) from error
        except CheckinError as error:
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain) from error
        finally:
            self.client = None

    def _request(self, path, *, body=None, write=False, before_submit=None):
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        if write and before_submit is not None:
            before_submit()
        try:
            if body is None:
                response = self.client.get(BASE + path, timeout=(10, 20),
                                           allow_redirects=False)
            else:
                response = self.client.post(BASE + path, json=body,
                                            timeout=(10, 20),
                                            allow_redirects=False)
        except RequestException as error:
            raise ActivityError('官方结果暂未核实，请刷新查询。' if write
                                else '连接全球通服务失败，请稍后刷新。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        if response.status_code != 200:
            raise ActivityError(f'全球通服务 HTTP {response.status_code}。',
                                'UPSTREAM_HTTP', uncertain=write)
        try:
            value = response.json()
        except (ValueError, TypeError) as error:
            raise ActivityError('全球通响应格式异常。', 'UPSTREAM_FORMAT',
                                uncertain=write) from error
        if not isinstance(value, dict) or 'status' not in value:
            raise ActivityError('全球通响应格式异常。', 'UPSTREAM_FORMAT',
                                uncertain=write)
        code = str(value['status'])
        if code == '-800':
            raise ActivityError('官方请求频繁，请稍后再试。', 'RATE_LIMITED', 429)
        if code != '1':
            message = str(value.get('msg') or '官方暂未允许此操作')[:300]
            error = ActivityError(message, code[:40] or 'UPSTREAM_REJECTED', 409,
                                  uncertain=write and code in ('500', '502', '503'))
            error.official_code = code
            raise error
        return value.get('data')

    def _load(self):
        profile = self._profile()
        tier = str(profile.get('userLevel'))
        eligible = tier in TIERS
        tier_name = str(profile.get('levelName') or TIERS.get(tier)
                        or ('非全球通用户' if tier in ('6', '7') else '未知等级'))
        phone = str(profile.get('phone') or '')
        snapshot = self.context.provider() or {}
        expected = str(snapshot.get('phone') or '')
        if re.fullmatch(r'1\d{10}', phone) and expected and phone != expected:
            raise ActivityError('活动返回账号与共享账号不一致，本次已停止。',
                                'ACCOUNT_MISMATCH', 409)
        if not eligible:
            self._state = {'eligible': False, 'tier': tier, 'tier_name': tier_name,
                           'rows': [], 'resignable': [], 're_sign_num': None}
            return self._state
        data = self._request('/sign/info')
        if not isinstance(data, dict) or not isinstance(data.get('signDates'), list):
            raise ActivityError('未取得有效的官方签到日历。', 'SIGN_STATE_MISSING', 409)
        rows = []
        for row in data['signDates']:
            if not isinstance(row, dict) or row.get('signStatus') not in (-1, 0, 1, 2):
                raise ActivityError('官方签到日历项目格式异常。',
                                    'SIGN_STATE_MISSING', 409)
            rows.append(row)
        resignable = []
        for row in rows:
            day, task_id = _day_number(row), _task_id(row)
            if row.get('signStatus') == 0 and _truthy(row.get('reSign')) \
                    and day is not None and task_id is not None:
                resignable.append({'dayNum': day, 'taskId': task_id})
        resignable.sort(key=lambda item: item['dayNum'])
        self._state = {'eligible': True, 'tier': tier, 'tier_name': tier_name,
                       'rows': rows, 'resignable': resignable,
                       're_sign_num': data.get('reSignNum')}
        return self._state

    def _profile(self):
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        try:
            response = self.client.post(
                BASE + '/member/func/queryVipLevel.do',
                data={'sspId': '75628', 'tag': 'qqtindex'},
                headers={'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'},
                timeout=(10, 20), allow_redirects=False)
        except RequestException as error:
            raise ActivityError('连接全球通服务失败，请稍后刷新。',
                                'UPSTREAM_NETWORK') from error
        if response.status_code != 200:
            raise ActivityError(f'全球通服务 HTTP {response.status_code}。',
                                'UPSTREAM_HTTP')
        try:
            value = response.json()
        except (ValueError, TypeError) as error:
            raise ActivityError('全球通响应格式异常。', 'UPSTREAM_FORMAT') from error
        if not isinstance(value, dict) or str(value.get('status')) != '1' \
                or not isinstance(value.get('data'), dict) \
                or 'userLevel' not in value['data']:
            code = str(value.get('status')) if isinstance(value, dict) else ''
            if code == '-800':
                raise ActivityError('官方请求频繁，请稍后再试。', 'RATE_LIMITED', 429)
            raise ActivityError('未取得全球通等级，请稍后重试。',
                                'UPSTREAM_FORMAT', 409)
        return value['data']

    def observe(self):
        state = self._load()
        if not state['eligible']:
            return {'done': True, 'eligible': False,
                    'summary': f"官方识别为{state['tier_name']}，不符合全球通补签资格",
                    'fields': {'全球通等级': state['tier_name'],
                               '等级代码': state['tier']},
                    'remaining': 0, 'prizes': []}
        today = self.now().day
        today_rows = [r for r in state['rows'] if _day_number(r) == today]
        today_signed = bool(today_rows) and all(
            r.get('signStatus') != 0 for r in today_rows)
        signed = sum(1 for r in state['rows'] if r.get('signStatus') == 1)
        days = '、'.join(str(item['dayNum']) + '日'
                         for item in state['resignable']) or '—'
        return {'done': not state['resignable'], 'eligible': True,
                'summary': (f"可补签{len(state['resignable'])}天"
                            if state['resignable'] else '暂无可补签日期'),
                'fields': {'全球通等级': state['tier_name'],
                           '本月已签天数': signed,
                           '今日签到': '已签' if today_signed else '未签（由星动日执行）',
                           '官方剩余补签次数': state['re_sign_num']
                           if state['re_sign_num'] is not None else '—',
                           '可补签日期': days},
                'remaining': len(state['resignable']), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        state = self._load()
        if not state['eligible']:
            observation = self.observe()
            return {'done': True, 'message': observation['summary'],
                    'prizes': [], 'observation': observation}
        limit = min(3, max(0, int(self.context.settings.get('max_resign', 3))))
        todo = state['resignable'][:limit]
        done, skipped = 0, []
        for item in todo:
            try:
                self._request('/sign/finshResignTask',
                              body={'dayNum': item['dayNum'],
                                    'taskId': item['taskId'], 'sspId': '75628'},
                              write=True, before_submit=before_submit)
                done += 1
            except ActivityError as error:
                if error.uncertain or error.code in ('RATE_LIMITED', '-800'):
                    raise
                if any(word in str(error) for word in ('已签', '已补', '重复')):
                    done += 1
                    continue
                skipped.append(f"{item['dayNum']}日：{error}")
        observation = self.observe()
        message = f'已补签{done}天' if done else '暂无可补签日期'
        if skipped:
            message += '；' + '；'.join(skipped)
        return {'done': observation['done'], 'message': message,
                'prizes': [], 'observation': observation}


def make_client(context):
    return QqtSignClient(context)
