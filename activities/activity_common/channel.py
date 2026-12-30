"""Channel-credential activities (WeChat/H5 cookie channels).

Some province activities only exist on a channel the shared APP login
cannot mint (Henan H5 cookie, Zhengzhou WeChat openId, Fujian mini
program token). The user pastes that channel credential once on the
activity page; it is kept in the activity's encrypted client state,
never returned by status, and the scheduler skips unconfigured
accounts. Subclasses implement ``_fetch`` (read-only, may be None)
and ``_submit`` (the daily write).
"""
from contextlib import contextmanager
from datetime import datetime

from recharge.cmcc import SHANGHAI
from workspace.http_transport import RequestException, requests

from .base import ActivityError


class ChannelCredentialClient:
    credential_label = '渠道凭据'

    def __init__(self, context):
        self.context = context
        self.session = None

    @contextmanager
    def connect(self):
        self.session = requests.Session(impersonate='chrome')
        try:
            yield self
        finally:
            self.session.close()
            self.session = None

    # -- credential ---------------------------------------------------------
    def credential(self):
        return str(self.context.state_get('channel_credential', '') or '')

    def normalize_credential(self, value):
        value = str(value or '').strip()
        if not value or len(value) > 4096 or any(ord(c) < 32 for c in value):
            raise ActivityError(f'请粘贴有效的{self.credential_label}。',
                                'INVALID_CREDENTIAL', 400)
        return value

    # -- subclass hooks -------------------------------------------------------
    def _fetch(self, credential):
        return None

    def _submit(self, credential, before_submit):
        raise NotImplementedError

    # -- scheduler contract ---------------------------------------------------
    def _today(self):
        return datetime.now(SHANGHAI).date().isoformat()

    def observe(self):
        credential = self.credential()
        if not credential:
            return {'done': False, 'eligible': True,
                    'summary': f'待配置{self.credential_label}，配置后自动执行',
                    'fields': {'渠道凭据': '未配置'}, 'remaining': None,
                    'prizes': []}
        last = self.context.state_get('last_done', {})
        done = isinstance(last, dict) and last.get('date') == self._today()
        fields = {'渠道凭据': '已配置'}
        summary = '今日已完成' if done else '今日待执行'
        fetched = None
        try:
            fetched = self._fetch(credential)
        except ActivityError:
            fetched = None
        if isinstance(fetched, dict):
            fields.update(fetched.get('fields') or {})
            if fetched.get('done') is not None:
                done = bool(fetched['done'])
            summary = fetched.get('summary') or summary
        return {'done': done, 'eligible': True, 'summary': summary,
                'fields': fields, 'remaining': None, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        if kind == 'configure':
            value = self.normalize_credential((payload or {}).get('credential'))
            self.context.state_set('channel_credential', value)
            return {'done': False,
                    'message': f'{self.credential_label}已保存到本机加密存储，'
                               '自动任务将按地区调度执行。',
                    'prizes': [], 'observation': self.observe()}
        credential = self.credential()
        if not credential:
            raise ActivityError(f'请先在本页配置{self.credential_label}。',
                                'CREDENTIAL_REQUIRED', 409)
        result = self._submit(credential, before_submit) or {}
        if result.get('done', True):
            self.context.state_set('last_done', {'date': self._today()})
        observation = self.observe()
        return {'done': bool(result.get('done', True)),
                'message': result.get('message') or '已执行，奖品以官方记录为准。',
                'prizes': result.get('prizes') or [],
                'observation': observation}

    def request_json(self, method, url, *, write=False, before_submit=None,
                     **kwargs):
        if write and before_submit is not None:
            before_submit()
        try:
            response = self.session.request(method, url, timeout=(10, 25),
                                            allow_redirects=False, **kwargs)
        except RequestException as error:
            raise ActivityError('请求中断，结果待核实；本次没有自动重发。' if write
                                else '连接官方服务失败，请稍后重试。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        if response.status_code in (401, 403):
            raise ActivityError('渠道凭据已失效，请在本页重新配置。',
                                'CREDENTIAL_EXPIRED', 401)
        if response.status_code != 200:
            raise ActivityError(f'官方服务 HTTP {response.status_code}。',
                                'UPSTREAM_HTTP', uncertain=write)
        try:
            value = response.json()
        except ValueError as error:
            raise ActivityError('官方响应格式有误，未确认操作结果。',
                                'UPSTREAM_FORMAT', uncertain=write) from error
        return value


def official_message(value):
    """Best-effort human message from a provincial JSON envelope."""
    if isinstance(value, dict):
        for key in ('msg', 'message', 'resultMsg', 'desc', 'info'):
            if isinstance(value.get(key), str) and value[key].strip():
                return value[key].strip()[:200]
        data = value.get('data')
        if isinstance(data, dict):
            return official_message(data)
    return ''
