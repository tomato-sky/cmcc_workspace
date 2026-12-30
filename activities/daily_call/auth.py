"""活动页鉴权：用「账号管理」保活的 APP 登录态换活动 jwt。

链路（与抓包一致）：账号管理保活的 APP Cookie → 活动页 → `qwhdsso/login` 给的
`appTokenLogin?sid=` → 换 jwt → 活动接口。令牌按账号存入 credential_cache 复用，
活动包不自建登录、不重复换票、不保存号码。
"""
from contextlib import contextmanager
import re
from urllib.parse import urljoin, urlsplit

from recharge.cmcc import APP_UA
try:
    from workspace.accounts.login import APP_CLIENT_VERSION_NAME
except ImportError:
    APP_CLIENT_VERSION_NAME = '12.5.9'
from workspace.http_transport import requests

ENTRY = 'https://wx.10086.cn/hlwyxhdhub/act-nativeRetain/1026101320'
ORIGIN = 'https://wx.10086.cn'
SSO = ORIGIN + '/qwhdsso'
API = ORIGIN + '/hlwyxhdhub/api/nativeRetain/'
SCOPE = 'daily-call'
APP_VERSION = APP_CLIENT_VERSION_NAME
PHONE = re.compile(r'1[3-9]\d{9}')
SESSION = re.compile(r'(?i)(?:^|;)\s*JSESSIONID=')
LOGIN_PATH = re.compile(r"var\s+loginPath\s*=\s*['\"]([^'\"]+)['\"]")


class ActivityAuthError(Exception):
    def __init__(self, message, code='APP_LOGIN_REQUIRED', status=401):
        super().__init__(message)
        self.code, self.status = code, status


def snapshot_of(provider):
    """账号管理维护的登录态；换票前先确认 cookie 与号码可用。"""
    try:
        value = provider() if callable(provider) else provider
    except Exception as error:
        raise ActivityAuthError('暂时无法读取共享账号登录态，请稍后重试。',
                                'APP_CREDENTIALS_UNAVAILABLE', 503) from error
    if not isinstance(value, dict) or not SESSION.search(str(value.get('cookie') or '')):
        raise ActivityAuthError('共享 APP 登录不可用，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401)
    if not PHONE.fullmatch(str(value.get('phone') or '')):
        raise ActivityAuthError('共享账号缺少有效号码，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401)
    if str(value.get('primary_status') or 'active') == 'login_required':
        raise ActivityAuthError('共享账号需要重新登录，请在账号管理填写验证码。', 'APP_LOGIN_REQUIRED', 401)
    return value


def _official(value, base=ORIGIN):
    value = urljoin(base, value)
    parts = urlsplit(value)
    if parts.scheme != 'https' or parts.netloc != 'wx.10086.cn':
        raise ActivityAuthError('活动登录跳转到了不受支持的地址，本次已停止。', 'SSO_REDIRECT', 502)
    return value


def _exchange(session, snapshot, entry=ENTRY):
    """APP Cookie → 活动 jwt；跳转次数与超时都收紧，避免拖住调度。"""
    entry = _official(entry)
    url, response = entry, session.get(entry, timeout=(5, 10), allow_redirects=False)
    for _ in range(4):
        if response.status_code not in (301, 302, 303, 307, 308):
            break
        url = _official(response.headers.get('location', ''), url)
        response = session.get(url, timeout=(5, 10), allow_redirects=False)
    if response.status_code != 200:
        raise ActivityAuthError('活动登录入口暂不可用，请稍后重试。', 'APP_SSO_HTTP', 502)
    match = LOGIN_PATH.search(response.text)
    if match is None or not match.group(1).startswith('/appTokenLogin?sid='):
        raise ActivityAuthError('活动页未返回 APP 登录入口，请稍后重试。', 'APP_SSO_ENTRY', 502)
    profile = snapshot.get('profile') or {}
    try:
        result = session.post(_official('/qwhdsso' + match.group(1)), json={
            'jwtToken': None, 'token': snapshot['cookie'],
            'provinceCode': str(profile.get('provinceCode', '')),
            'cityCode': str(profile.get('cityCode', '')),
            'userCheckId': format(int(snapshot['phone']), 'x'),
            'carrierOperator': str(profile.get('carrierOperator') or '002'),
            'appVersionCode': APP_VERSION, 'took': 0,
        }, headers={'Referer': url, 'Content-Type': 'application/json;charset=UTF-8'},
            timeout=(8, 15), allow_redirects=False)
    except Exception as error:
        raise ActivityAuthError('连接活动认证服务失败，请稍后重试。', 'UPSTREAM_NETWORK', 502) from error
    if result.status_code != 200:
        raise ActivityAuthError(f'活动认证 HTTP {result.status_code}，请稍后重试。', 'APP_SSO_HTTP', 502)
    try:
        value = result.json()
    except ValueError as error:
        raise ActivityAuthError('活动认证响应格式异常。', 'APP_SSO_FORMAT', 502) from error
    data = (value or {}).get('data')
    if str((value or {}).get('code')) != 'SUCCESS' or not isinstance(data, dict):
        raise ActivityAuthError('活动认证暂未完成，请稍后重试。', 'APP_SSO_FAILED', 502)
    if isinstance(data.get('url'), str) and data['url']:
        session.get(_official(data['url'], url), timeout=(5, 10), allow_redirects=False)
    return {'serviceNum': str(data.get('serviceNum') or snapshot['phone'])}


@contextmanager
def authorized(provider, credential_cache=None, *, factory=None, entry=ENTRY,
               scope=SCOPE, snapshot_id=None):
    """产出已鉴权的活动会话：令牌走 credential_cache 按账号复用。"""
    snapshot = snapshot_of(provider)
    if snapshot_id:
        snapshot = {**snapshot, 'id': snapshot_id}
    session = (factory or (lambda: requests.Session(impersonate='chrome')))()
    session.headers.update({'User-Agent': APP_UA, 'Origin': ORIGIN, 'Referer': entry})
    try:
        if credential_cache is None:
            _exchange(session, snapshot, entry)
        else:
            credential_cache.connect(
                scope, snapshot, session,
                lambda: _exchange(session, snapshot, entry))
        yield session
    finally:
        session.close()
