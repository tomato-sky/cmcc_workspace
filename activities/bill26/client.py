"""年度通信人设 (bill26) protocol client.

The activity lives on hlwyxhdhub and uses its own HLWHD session scope so it
cannot disturb daily-call.  The official end date is unpublished (public
reports mention 25 Jan without a year), therefore the module ships
default-disabled/temporary and relies on the official ``activityState``
instead of a guessed end date.
"""
from contextlib import contextmanager
import re
import uuid

from activities.activity_common.base import ActivityError
from activities.daily_call.auth import ActivityAuthError, authorized
from recharge.cmcc import APP_UA
from workspace.feature_runtime import feature_running
from workspace.http_transport import RequestException, requests

ENTRY = 'https://wx.10086.cn/hlwyxhdhub/act-bill26/1026120226?channelId=P00000050508'
ORIGIN = 'https://wx.10086.cn'
API = ORIGIN + '/hlwyxhdhub/api/bill26'
SCOPE = 'hlwyxhdhub:bill26:1026120226'

SPEC = {
    'id': 'bill26', 'title': '年度通信人设', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '生成报告', 'draw': '使用抽奖券', 'match': '提交互填暗号'},
    'default_enabled': False, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '官方截止时间未公开，公开线报称 1 月 25 日结束（年份未明示），默认关闭；'
            '确认仍在期后在平台管理开启。自动抽奖默认关，避免消耗抽奖券。',
    'extra_settings': {
        'auto_draw': ('bool', False, '自动使用抽奖券（默认关）'),
        'max_draws': ('int', 10, '单次最多抽奖次数'),
        'stop_on_miss': ('bool', True, '未中奖即停止抽奖'),
        'match_code': ('str', '', '对方互填暗号（手动提交时使用）'),
    },
    'own_scopes': (SCOPE,),
}


def _int(value, default=0):
    return value if type(value) is int and value >= 0 else default


class Bill26Client:
    def __init__(self, context, *, session_factory=None):
        self.context = context
        self.session_factory = session_factory or (lambda: requests.Session(impersonate='chrome'))
        self.session = None
        self.snapshot = None
        self._state = None

    @contextmanager
    def connect(self):
        try:
            with authorized(self.context.provider, self.context.cache,
                            factory=self.session_factory, entry=ENTRY,
                            scope=SCOPE,
                            snapshot_id=self.context.login_id) as session:
                self.session = session
                yield self
        except ActivityAuthError as error:
            raise ActivityError(str(error), error.code, error.status) from error
        except RequestException as error:
            raise ActivityError('连接年度通信人设服务失败，请稍后重试。',
                                'UPSTREAM_NETWORK') from error
        finally:
            self.session = None

    def _call(self, path, body=None, *, write=False, before_submit=None,
              headers=None, recover=True):
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        if write and before_submit is not None:
            before_submit()
        request_headers = {'Content-Type': 'application/json;charset=UTF-8',
                           'login-check': '1', 'Origin': ORIGIN, 'Referer': ENTRY}
        request_headers.update(headers or {})
        try:
            response = self.session.post(API + path, json=body or {},
                                         headers=request_headers,
                                         timeout=(10, 25), allow_redirects=False)
        except RequestException as error:
            raise ActivityError('官方结果暂未核实，请刷新查询。' if write
                                else '连接活动服务失败，请稍后刷新。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        try:
            value = response.json()
        except (ValueError, TypeError):
            value = None
        code = str(value.get('code')) if isinstance(value, dict) else ''
        auth_like = response.status_code in (401, 403) or code in (
            'GOTO_LOGIN', '401', '403', '100002', '40006')
        if auth_like and not write and recover and self.context.cache is not None \
                and getattr(self.session, '_credential_binding', None):
            # Re-establish only this activity's HLWHD session, once, on an
            # explicit auth rejection of a read-only request.
            recovered = self.context.cache.recover(self.session)
            if recovered:
                self.session.headers.update(
                    {'User-Agent': APP_UA, 'Origin': ORIGIN, 'Referer': ENTRY})
                return self._call(path, body, write=False, headers=headers,
                                  recover=False)
        if response.status_code != 200 or not isinstance(value, dict):
            raise ActivityError('官方响应格式异常，未确认操作结果。',
                                'UPSTREAM_FORMAT', uncertain=write)
        if code not in ('0', '0000'):
            message = str(value.get('msg') or value.get('message')
                          or '官方暂未允许此操作')[:300]
            error = ActivityError(message, code or 'UPSTREAM_REJECTED', 409,
                                  uncertain=write and code in ('500', '502', '503'))
            error.official_code = code
            raise error
        data = value.get('data')
        return data if isinstance(data, dict) else {}

    def _load(self):
        entry = self._call('/entry')
        match = {}
        try:
            match = self._call('/matchList')
        except ActivityError:
            # The report may not exist yet; entry state remains authoritative
            # for whether prepare is needed.
            match = {}
        self._state = {'entry': entry, 'match': match}
        return self._state

    @staticmethod
    def _report_id(state):
        match = state.get('match') or {}
        me = match.get('me') if isinstance(match.get('me'), dict) else {}
        report = (state.get('entry') or {}).get('report') or {}
        value = me.get('reportId') or report.get('reportId') or ''
        return str(value) if re.fullmatch(r'[A-Za-z0-9]{4,32}', str(value)) else ''

    def observe(self):
        state = self._load()
        entry, match = state['entry'], state['match']
        activity_state = str(entry.get('activityState') or 'NORMAL')
        tickets = _int(entry.get('ticketCount'))
        ready = bool(entry.get('reportReady'))
        quota = match.get('quota') if isinstance(match.get('quota'), dict) else {}
        round_info = match.get('round') if isinstance(match.get('round'), dict) else {}
        report_id = self._report_id(state)
        auto_draw = bool(self.context.settings.get('auto_draw'))
        done = ready and (not auto_draw or tickets == 0)
        if activity_state != 'NORMAL':
            return {'done': True, 'eligible': False,
                    'summary': f'官方活动状态为 {activity_state}，当前不可参与',
                    'fields': {'活动状态': activity_state, '抽奖券': tickets,
                               '报告状态': '已生成' if ready else '未生成',
                               '本号暗号': report_id or '—'},
                    'remaining': tickets, 'prizes': []}
        return {'done': done, 'eligible': True,
                'summary': ('年度报告已生成' if ready else '年度报告待生成')
                           + f'，抽奖券{tickets}张',
                'fields': {
                    '活动状态': activity_state,
                    '报告状态': '已生成' if ready else '未生成',
                    '抽奖券': tickets,
                    '每日券': '可领取/已计入' if entry.get('dailyTicket') else '—',
                    '本号暗号': report_id or '生成报告后显示',
                    '今日已匹配': quota.get('matchedToday', '—'),
                    '今日已输入暗号': quota.get('inputUsed', '—'),
                    '每日输入上限': quota.get('inputLimit', '—'),
                    '本轮标签': round_info.get('myTag') or '—',
                    '寻找标签': round_info.get('seekingTagName')
                                or round_info.get('seekingTag') or '—',
                },
                'remaining': tickets, 'prizes': []}

    def _prepare(self, before_submit):
        data = self._call('/prepare', {'agree': 1}, write=True,
                          before_submit=before_submit)
        return data

    def _draw(self, before_submit):
        state = self._load()
        entry = state['entry']
        if str(entry.get('activityState') or 'NORMAL') != 'NORMAL':
            return [], '官方活动当前不可抽奖。'
        tickets = _int(entry.get('ticketCount'))
        budget = min(tickets, max(0, int(self.context.settings.get('max_draws', 10))))
        prizes, messages = [], []
        for _ in range(budget):
            data = self._call('/draw', {}, write=True, before_submit=before_submit,
                              headers={'Idempotency-Key': uuid.uuid4().hex})
            prize = data.get('prize') if isinstance(data.get('prize'), dict) else {}
            name = str(prize.get('name') or '').strip()
            status = str(data.get('resultStatus') or '')
            won = status in ('WIN', 'GET_PRIZE') and '谢谢' not in name
            if won:
                prizes.append({'name': name or '年度通信人设奖品', 'status': '已中奖'})
                messages.append(f'抽中{name or "奖品"}')
            else:
                messages.append('抽奖未中奖')
                if self.context.settings.get('stop_on_miss', True):
                    break
            tickets = _int(data.get('ticketCount'), max(0, tickets - 1))
            if tickets <= 0:
                break
        if not budget:
            messages.append('当前没有可用抽奖券')
        return prizes, '；'.join(messages)

    def _match(self, before_submit):
        code = str(self.context.settings.get('match_code') or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9]{4,32}', code):
            raise ActivityError('请先在自动设置中填写对方互填暗号。',
                                'MATCH_CODE_REQUIRED', 400)
        state = self._load()
        if code == self._report_id(state):
            raise ActivityError('不能填写本号暗号，请填写对方暗号。',
                                'MATCH_CODE_SELF', 400)
        data = self._call('/match', {'reportId': code}, write=True,
                          before_submit=before_submit)
        event_id = data.get('eventId')
        if event_id:
            self._call('/ackEvent', {'eventId': event_id}, write=True,
                       before_submit=before_submit)
        result = str(data.get('result') or '')
        if result == 'MATCHED':
            return '互填匹配成功，双方抽奖券以官方记录为准。'
        return '暗号已提交，等待对方互填后匹配。'

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        state = self._state or self._load()
        entry = state['entry']
        if str(entry.get('activityState') or 'NORMAL') != 'NORMAL':
            observation = self.observe()
            return {'done': True, 'message': observation['summary'],
                    'prizes': [], 'observation': observation}
        if kind == 'match':
            messages.append(self._match(before_submit))
        else:
            if not entry.get('reportReady'):
                prepared = self._prepare(before_submit)
                report = prepared.get('report') if isinstance(
                    prepared.get('report'), dict) else {}
                tag = str(report.get('identityTag') or '').strip()
                messages.append('年度通信报告已生成' + (f'（{tag}）' if tag else ''))
                state = self._load()
            if kind == 'draw' or (kind == 'action'
                                  and self.context.settings.get('auto_draw')):
                drawn, note = self._draw(before_submit)
                prizes.extend(drawn)
                messages.append(note)
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '年度报告已生成，无需重复提交。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return Bill26Client(context)
