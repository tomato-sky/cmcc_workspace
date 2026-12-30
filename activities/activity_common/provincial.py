"""Provincial activity sessions: Beijing H5 unified login, Fujian BASS.

Both are minted from the shared APP login through the official
getBigNetToken ticket bridge, so no extra credential is stored:
Beijing exchanges the ticket at h5.bj.10086.cn ActivityUnifyLogin,
Fujian exchanges it at wap.fj.10086.cn loginByHangYan for the APP
channel BASS bearer (reused until the server explicitly rejects it).
"""
from contextlib import contextmanager
import time

from recharge.cmcc import APP_UA
from workspace.accounts.login import AppLoginError, AppLoginSession
from workspace.accounts.tokens import fetch_big_net_token
from workspace.http_transport import RequestException, requests

from .base import ActivityError
from .clients import _snapshot

BJ_ORIGIN = 'https://h5.bj.10086.cn'
FJ_ORIGIN = 'https://wap.fj.10086.cn'
FJ_ENTRY = ('https://h.app.coc.10086.cn/activity/transferXcx/index.html'
            '?platform=cmcc&appId=3998516324156551&path=pages%2Findex%2Findex'
            '&miniProgramType=0&channelId=P00000025132&yx=1138987001')


def big_net_ticket(context, *, source_id, url):
    snapshot = _snapshot(context.provider)
    try:
        flow = AppLoginSession.from_credentials(snapshot)
        code, token, _ = fetch_big_net_token(
            flow, source_id=source_id, url=url, phone=snapshot['phone'])
    except AppLoginError as error:
        raise ActivityError('APP 活动认证未完成，请恢复共享账号登录。',
                            'APP_LOGIN_REQUIRED', 401) from error
    except RequestException as error:
        raise ActivityError('连接统一认证换票服务失败，请稍后重试。',
                            'UPSTREAM_NETWORK') from error
    if code != '000000' or not token:
        raise ActivityError(f'统一认证换票未通过（{code}），请恢复共享账号登录。',
                            'APP_LOGIN_REQUIRED', 401)
    return snapshot, token


class BeijingSession:
    """h5.bj.10086.cn unified-login token session (result=0 envelope)."""

    def __init__(self, context, *, entry, source_id='026033'):
        self.context, self.entry, self.source_id = context, entry, source_id
        self.session = self.token = None
        self.snapshot = None

    @contextmanager
    def connect(self):
        snapshot, ticket = big_net_ticket(
            self.context, source_id=self.source_id, url=self.entry)
        self.snapshot = snapshot
        session = requests.Session(impersonate='chrome')
        self.session = session
        session.headers.update({'User-Agent': APP_UA, 'Referer': self.entry,
                                'Origin': BJ_ORIGIN,
                                'Accept': 'application/json'})
        try:
            try:
                response = session.get(
                    BJ_ORIGIN + '/ActivityUnifyLogin/uniTokenValidateH5',
                    params={'token': ticket}, timeout=(10, 25),
                    allow_redirects=False)
                value = response.json()
            except (RequestException, ValueError) as error:
                raise ActivityError('北京统一认证失败，请稍后重试。',
                                    'UPSTREAM_NETWORK') from error
            token = value.get('token') if isinstance(value, dict) else None
            if not isinstance(token, str) or not token:
                data = value.get('data') if isinstance(value, dict) else None
                token = data.get('token') if isinstance(data, dict) else None
            if not isinstance(token, str) or not token:
                raise ActivityError('北京统一认证未返回活动令牌，账号可能非北京移动。',
                                    'INELIGIBLE', 409)
            self.token = token
            yield self
        finally:
            session.close()
            self.session = None
            self.token = None

    def call(self, path, body=None, *, method='POST', params=None,
             write=False, before_submit=None, accept_results=(), body_token=True):
        if write and before_submit is not None:
            before_submit()
        query = {'transactionid': str(int(time.time() * 1000)),
                 'token': self.token, **(params or {})}
        try:
            response = self.session.request(
                method, BJ_ORIGIN + path, params=query,
                **({'json': ({'token': self.token, **(body or {})} if body_token else (body or {}))}
                   if method == 'POST' else {}),
                timeout=(10, 25), allow_redirects=False)
            value = response.json()
        except (RequestException, ValueError) as error:
            raise ActivityError('请求中断，结果待核实；本次没有自动重发。' if write
                                else '连接北京活动服务失败，请稍后重试。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        if response.status_code != 200 or not isinstance(value, dict):
            raise ActivityError('北京活动服务响应异常，未确认操作结果。',
                                'UPSTREAM_FORMAT', uncertain=write)
        result = str(value.get('result', ''))
        if result not in ('0', *accept_results):
            message = str(value.get('msg') or value.get('message')
                          or f'官方暂未允许此操作（result={result}）')[:200]
            error = ActivityError(message, result or 'UPSTREAM_REJECTED', 409)
            error.official_code = result
            raise error
        return value


class FujianBassSession:
    """wap.fj.10086.cn BASS bearer session (APP channel)."""

    def __init__(self, context, *, app_id='0', referer=None):
        self.context = context
        self.app_id = app_id
        self.referer = referer or (FJ_ORIGIN + '/')
        self.session = self.snapshot = None

    def _mint(self):
        snapshot, ticket = big_net_ticket(
            self.context, source_id='028002', url=FJ_ENTRY)
        self.snapshot = snapshot
        try:
            response = self.session.post(
                FJ_ORIGIN + '/bass-applet-authServer/auth/loginByHangYan',
                json={'openId': '1231', 'token': ticket,
                      'appId': 26, 'timestamp': int(time.time() * 1000)},
                timeout=(10, 25), allow_redirects=False)
            value = response.json()
        except (RequestException, ValueError) as error:
            raise ActivityError('福建活动登录失败，请稍后重试。',
                                'UPSTREAM_NETWORK') from error
        data = value.get('data') if isinstance(value, dict) else None
        if not isinstance(data, dict) or str(value.get('code')) not in ('0', '0000') \
                or not isinstance(data.get('token'), str) or not data['token']:
            raise ActivityError('福建活动登录未通过，账号可能非福建移动。',
                                'INELIGIBLE', 409)
        if data.get('phone') and data['phone'] != snapshot['phone']:
            raise ActivityError('福建活动认证返回的账号不一致，本次已停止。',
                                'ACCOUNT_MISMATCH', 409)
        self.context.state_set('bass_token', data['token'])
        return data['token']

    @contextmanager
    def connect(self):
        self.snapshot = _snapshot(self.context.provider)
        session = requests.Session(impersonate='chrome')
        self.session = session
        session.headers.update({
            'User-Agent': APP_UA + ' leadeon/12.5.7/CMCCIT',
            'Referer': self.referer, 'Origin': FJ_ORIGIN,
            'Accept': 'application/json'})
        try:
            token = self.context.state_get('bass_token', '')
            if not token:
                token = self._mint()
            session.headers['Authorization'] = 'Bearer ' + token
            yield self
        finally:
            session.close()
            self.session = None

    def call(self, path, body=None, *, method='GET', write=False,
             before_submit=None, accept_codes=(), _retried=False):
        if write and before_submit is not None:
            before_submit()
        payload = {'appId': self.app_id,
                   'timestamp': int(time.time() * 1000), **(body or {})}
        try:
            response = self.session.request(
                method, FJ_ORIGIN + path,
                **({'json': payload} if method == 'POST'
                   else {'params': payload}),
                timeout=(10, 25), allow_redirects=False)
            value = response.json()
        except (RequestException, ValueError) as error:
            raise ActivityError('请求中断，结果待核实；本次没有自动重发。' if write
                                else '连接福建活动服务失败，请稍后重试。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        code = str(value.get('code', '')) if isinstance(value, dict) else ''
        if (response.status_code == 401 or code in ('401', 'BASS-0001')) \
                and not write and not _retried:
            # Bearer explicitly rejected on a read: remint once, bounded.
            self.context.state_set('bass_token', '')
            self.session.headers['Authorization'] = 'Bearer ' + self._mint()
            return self.call(path, body, method=method, accept_codes=accept_codes,
                             _retried=True)
        if response.status_code != 200 or not isinstance(value, dict):
            raise ActivityError('福建活动服务响应异常，未确认操作结果。',
                                'UPSTREAM_FORMAT', uncertain=write)
        if value.get('success') is True or code in ('0', '0000', '200', '',
                                                   *accept_codes):
            return value.get('data')
        message = str(value.get('msg') or value.get('message')
                      or f'官方暂未允许此操作（code={code}）')[:200]
        error = ActivityError(message, code or 'UPSTREAM_REJECTED', 409)
        error.official_code = code
        raise error

    def get(self, path, **kwargs):
        return self.call(path, method='GET', **kwargs)

    def post(self, path, body=None, **kwargs):
        return self.call(path, body, method='POST', **kwargs)
