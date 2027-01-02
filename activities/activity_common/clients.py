"""Session helpers shared by the expansion activities.

Three official realms are reused exactly as the existing modules use them:
COC3 rights market (``national-rights-market:member-benefits``, phone
header), QWHD DIY hub (``qwhdmark:1021122301`` shared cookie, or an
activity-specific scope when the session is bound to one activity), and
the Lingxi chat SSE endpoint (shared authCode via lingxi_token_provider).
"""
from contextlib import contextmanager
import base64
import hashlib
import html
import json
import re
import secrets
import time
import uuid
import zlib
from urllib.parse import urljoin, urlsplit

from features.checkin.client import CheckinClient, CheckinError
from features.lingxi.client import CHAT_URL, chat_lines, parse_sse
from features.member_benefits._common import AUTH as COC3_AUTH, ORIGIN as COC3_ORIGIN, SESSION_SCOPE
from recharge.cmcc import APP_UA
from workspace.feature_runtime import feature_running
from workspace.http_transport import CurlHttpVersion, RequestException, requests

from .base import ActivityError

QWHD_ORIGIN = 'https://wx.10086.cn'
QWHD_BASE = QWHD_ORIGIN + '/qwhdhub'
QWHD_SCOPE = 'qwhdmark:1021122301'
MARK_ENTRY = QWHD_BASE + '/qwhdmark/1021122301'


def _snapshot(provider):
    value = provider()
    if not isinstance(value, dict):
        # activity_credentials() returns None for a missing account and for
        # one whose shared APP status is no longer active.
        raise ActivityError(
            '共享账号不存在、已退出或 APP 登录状态需重新验证，'
            '请在账号管理恢复登录。', 'APP_LOGIN_REQUIRED', 401)
    if value.get('primary_status') == 'login_required':
        raise ActivityError(
            '共享 APP 登录已被官方判定失效，请在账号管理重新登录。',
            'APP_LOGIN_REQUIRED', 401)
    if not re.fullmatch(r'1[3-9]\d{9}', str(value.get('phone', ''))):
        raise ActivityError(
            '共享账号缺少有效手机号，凭据不完整，请在账号管理重新登录。',
            'APP_LOGIN_REQUIRED', 401)
    if (not isinstance(value.get('cookie'), str)
            or not re.search(r'(?i)(?:^|;)\s*JSESSIONID=', value['cookie'])):
        raise ActivityError(
            '共享 APP 凭据缺少 JSESSIONID 会话，请在账号管理重新登录。',
            'APP_LOGIN_REQUIRED', 401)
    return {**value, 'profile': dict(value.get('profile') or {})}


# SSO rejection codes that mean the shared APP cookie itself may be stale:
# refresh it once (host recover hook) and retry the exchange with the fresh
# snapshot, exactly like the older coupon/member-benefits clients. Format,
# network and rate-limit failures never trigger an APP refresh.
_RECOVERABLE_CODES = frozenset({
    'APP_LOGIN_REQUIRED', 'ACTIVITY_LOGIN_REQUIRED', 'SESSION_EXPIRED',
    'ACCOUNT_MISMATCH',
})


def _recover_hook(context):
    recover = getattr(context, 'recover', None)
    if recover is not None:
        return recover
    app = getattr(context, 'app', None)
    if app is not None:
        return app.extensions.get('app_identity_recover')
    return None


def _refresh_app_once(context, snapshot, state):
    """Force-refresh the shared APP credential at most once per connect."""
    if state.get('recovered'):
        return False
    recover = _recover_hook(context)
    if recover is None or not isinstance(snapshot, dict) \
            or not snapshot.get('phone'):
        return False
    state['recovered'] = True
    try:
        recover({**snapshot, 'id': context.login_id})
    except Exception as error:
        required = bool(getattr(error, 'login_required', False))
        raise ActivityError(
            f'自动刷新共享 APP 凭据失败：{error}',
            'APP_LOGIN_REQUIRED' if required else 'APP_CREDENTIAL_REFRESH_FAILED',
            401 if required else 502) from error
    return True


def _prepared_snapshot(context, state):
    """Snapshot for connect, auto-refreshing a broken APP credential once."""
    try:
        return _snapshot(context.provider)
    except ActivityError as error:
        raw = context.provider()
        if not _refresh_app_once(context, raw, state):
            raise
        try:
            return _snapshot(context.provider)
        except ActivityError as retry_error:
            raise ActivityError(
                f'{retry_error}（已自动刷新 APP 凭据一次仍不可用）',
                retry_error.code, retry_error.status) from error


def _initialize_with_recovery(context, state, session, authenticate):
    """Run an SSO exchange; on auth rejection refresh APP cookie and retry.

    The snapshot is re-read from the provider for every attempt so a
    credential rotation between connect and cache recovery is honoured.
    """
    snapshot = _prepared_snapshot(context, state)
    try:
        return authenticate(snapshot)
    except (ActivityError, CheckinError) as error:
        if getattr(error, 'code', '') not in _RECOVERABLE_CODES \
                and getattr(error, 'status', None) != 401:
            raise
        if not _refresh_app_once(context, snapshot, state):
            raise
        session.cookies.clear()
        session.headers.pop('phone', None)
        return authenticate(_snapshot(context.provider))


class Coc3Session:
    """COC3 rights-market session; reuses the member-benefits credential."""

    def __init__(self, context, *, entry, session_factory=None):
        self.context, self.entry = context, entry
        self.session_factory = session_factory or (lambda: requests.Session(impersonate='chrome'))
        self.session = self.snapshot = None

    def _login(self, session, snapshot):
        cookie = snapshot['cookie']
        data = self._raw(session, 'POST', COC3_AUTH, json={
            'ticket': cookie, 'ticketType': 11, 'businessType': 'RIGHTS_MARKET',
            'wxoaType': '', 'm1': '', 'm2': '', 's1': '', 's2': '', 'from': '', 'jsid': cookie,
        }, login=True)
        phone = snapshot['phone']
        if (not isinstance(data, dict) or not isinstance(data.get('token'), str) or not data['token']
                or data.get('mobileMask') != phone[:3] + '****' + phone[-4:]):
            raise ActivityError('官方认证未确认当前账号身份。', 'ACCOUNT_MISMATCH', 409)
        session.headers['phone'] = data['token']
        return {}

    @contextmanager
    def connect(self):
        state = {}
        self.snapshot = _prepared_snapshot(self.context, state)
        snapshot = {**self.snapshot, 'id': self.context.login_id}
        session = self.session_factory()
        self.session = session
        session.headers.update({'User-Agent': APP_UA, 'Origin': COC3_ORIGIN,
                                'Referer': self.entry, 'Accept': 'application/json'})

        def initialize():
            return _initialize_with_recovery(
                self.context, state, session,
                lambda snap: self._login(session, {**snap, 'id': self.context.login_id}))

        try:
            if self.context.cache is None:
                initialize()
            else:
                self.context.cache.connect(SESSION_SCOPE, snapshot, session,
                                           initialize, headers=('phone',))
            yield self
            if self.context.cache is not None:
                self.context.cache.sync(session)
        except RequestException as error:
            raise ActivityError('连接官方活动服务失败，请稍后重试。', 'UPSTREAM_NETWORK') from error
        finally:
            session.close()
            self.session = None

    def _raw(self, session, method, path, *, login=False, accept_codes=(), **kwargs):
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        url = path if path.startswith('https://') else COC3_ORIGIN + path
        response = session.request(method, url, timeout=(7, 18), allow_redirects=False, **kwargs)
        if response.status_code == 429:
            raise ActivityError('官方请求频繁，请稍后再试。', 'RATE_LIMITED', 429)
        if response.status_code == 401 or 300 <= response.status_code < 400:
            raise ActivityError('活动会话已失效。', 'SESSION_EXPIRED', 401)
        if response.status_code != 200:
            raise ActivityError(f'官方服务 HTTP {response.status_code}。', 'UPSTREAM_HTTP')
        try:
            value = response.json()
        except ValueError as error:
            raise ActivityError('官方响应格式有误。', 'UPSTREAM_FORMAT') from error
        if not isinstance(value, dict):
            raise ActivityError('官方响应格式有误。', 'UPSTREAM_FORMAT')
        code = str(value.get('code', value.get('resultCode', '')))
        if code == '10':
            raise ActivityError('官方要求验证，请在中国移动 APP 处理。', 'VERIFICATION_REQUIRED', 409)
        if code in ('999', '-800', '429'):
            raise ActivityError('官方请求频繁，请稍后再试。', 'RATE_LIMITED', 429)
        if code in ('40006', '-516', '926', '100002'):
            raise ActivityError('活动会话已失效。', 'SESSION_EXPIRED', 401)
        if code not in ('0', '200', '', *accept_codes):
            message = str(value.get('message') or value.get('msg') or '官方暂未允许此操作')[:200]
            error = ActivityError(message, code or 'UPSTREAM_REJECTED', 409)
            error.official_code = code
            raise error
        return value.get('data')

    def request(self, method, path, *, write=False, before_submit=None, accept_codes=(), **kwargs):
        if write and before_submit is not None:
            before_submit()
        try:
            return self._raw(self.session, method, path, accept_codes=accept_codes, **kwargs)
        except ActivityError as error:
            if (not write and error.code == 'SESSION_EXPIRED' and self.context.cache is not None
                    and self.context.cache.recover(self.session)):
                return self._raw(self.session, method, path, accept_codes=accept_codes, **kwargs)
            if write and error.code in ('UPSTREAM_HTTP', 'UPSTREAM_FORMAT'):
                error.uncertain = True
            raise
        except RequestException as error:
            raise ActivityError('请求中断，结果待核实；本次没有自动重发。' if write
                                else '连接官方活动服务失败，请稍后重试。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error

    def get(self, path, **kwargs):
        return self.request('GET', path, **kwargs)

    def post(self, path, body=None, **kwargs):
        return self.request('POST', path, json=body or {}, **kwargs)


class QwhdSession:
    """QWHD hub session. Default reuses the check-in realm; pass a distinct
    scope + entry for activities whose session binds to their own page."""

    def __init__(self, context, *, entry, scope=QWHD_SCOPE, session_factory=None):
        self.context, self.entry, self.scope = context, entry, scope
        self.auth = CheckinClient(context.provider, credential_cache=context.cache,
                                  session_factory=session_factory)
        self.session = self.snapshot = None

    def _authenticate(self, client, snapshot):
        if self.scope == QWHD_SCOPE:
            return self.auth._authenticate(client, snapshot)
        page = self.auth._follow(client, self.entry, source='活动入口')
        match = re.search(r"var\s+loginPath\s*=\s*['\"]([^'\"]+)['\"]", page.text)
        if not match or not match[1].startswith('/appTokenLogin?sid='):
            raise ActivityError('活动未返回 APP 登录入口。', 'APP_SSO_ENTRY')
        self.auth._current(snapshot)
        profile = snapshot['profile']
        response = client.post(QWHD_ORIGIN + '/qwhdsso' + match[1], json={
            'jwtToken': None, 'token': snapshot['cookie'],
            'provinceCode': str(profile.get('provinceCode', '')),
            'cityCode': str(profile.get('cityCode', '')),
            'userCheckId': format(int(snapshot['phone']), 'x'),
            'carrierOperator': str(profile.get('carrierOperator') or '002'),
            'appVersionCode': '12.5.6', 'took': 0,
        }, timeout=(10, 25), allow_redirects=False)
        if response.status_code != 200:
            raise ActivityError(f'APP 活动认证 HTTP {response.status_code}。', 'APP_SSO_HTTP')
        try:
            payload = response.json()
        except ValueError as error:
            raise ActivityError('APP 活动认证响应格式无效。', 'APP_SSO_FORMAT') from error
        if not isinstance(payload, dict) or payload.get('code') != 'SUCCESS' \
                or not isinstance((payload.get('data') or {}).get('url'), str):
            raise ActivityError('APP 活动认证未通过。', 'APP_SSO_FORMAT')
        self.auth._follow(client, payload['data']['url'], source='APP 换票回调')
        self.auth._current(snapshot)
        return {}

    def _ensure_entry(self):
        session = self.session
        token = next((c.value for c in session.cookies.jar if c.name == 'QWHD_SESSION_TOKEN'), '')
        if not token:
            if self.context.cache is not None and getattr(session, '_credential_binding', None):
                self.context.cache.invalidate(session)
            raise ActivityError('活动会话缺少登录凭据，请恢复共享账号登录。',
                                'ACTIVITY_LOGIN_REQUIRED', 401)
        tag = hashlib.sha256(token.encode()).hexdigest()
        route_key = 'qwhd-route:' + self.entry
        if self.context.state_get(route_key, {}).get('auth_tag') != tag:
            page = self.auth._follow(session, self.entry, source='活动入口')
            if urlsplit(page.url).netloc != 'wx.10086.cn':
                raise ActivityError('官方活动入口暂不可用，请稍后重新查询。', 'ENTRY_UNAVAILABLE', 409)
            current = next((c.value for c in session.cookies.jar
                            if c.name == 'QWHD_SESSION_TOKEN'), '')
            if not current:
                raise ActivityError('活动会话缺少登录凭据，请恢复共享账号登录。',
                                    'ACTIVITY_LOGIN_REQUIRED', 401)
            if current != token and self.context.cache is not None \
                    and getattr(session, '_credential_binding', None):
                self.context.cache.sync(session)
            self.context.state_set(route_key,
                                   {'auth_tag': hashlib.sha256(current.encode()).hexdigest()})

    @contextmanager
    def connect(self):
        state = {}
        snapshot = _prepared_snapshot(self.context, state)
        self.snapshot = snapshot
        client = self.auth.session_factory()
        self.session = client
        client.headers.update({'User-Agent': APP_UA, 'Origin': QWHD_ORIGIN, 'Referer': self.entry})

        def initialize():
            def authenticate(snap):
                self.snapshot = snap
                return self._authenticate(client, snap)
            return _initialize_with_recovery(self.context, state, client, authenticate)

        try:
            try:
                if self.context.cache is None:
                    initialize()
                else:
                    self.context.cache.connect(self.scope, {**snapshot, 'id': self.context.login_id},
                                               client, initialize)
            except CheckinError as error:
                raise ActivityError(str(error), error.code, error.status,
                                    uncertain=error.uncertain) from error
            except RequestException as error:
                raise ActivityError('连接 APP 活动认证服务失败，请稍后重试。',
                                    'UPSTREAM_NETWORK') from error
            self._ensure_entry()
            yield self
        finally:
            client.close()
            self.session = None

    def call(self, path, body=None, *, method='GET', write=False, before_submit=None,
             recover=True, base=QWHD_BASE):
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        if write:
            try:
                self.auth._current(self.snapshot)
            except CheckinError as error:
                raise ActivityError(str(error), error.code, error.status) from error
            if before_submit is not None:
                before_submit()
        try:
            response = self.session.request(
                method, base + path,
                headers={'Content-Type': 'application/json', 'login-check': '1'},
                **({'json': body or {}} if method == 'POST' else {'params': body or {}}),
                timeout=(10, 25), allow_redirects=False)
            value = response.json()
        except (RequestException, ValueError) as error:
            raise ActivityError('官方结果暂未核实，请刷新查询。' if write
                                else '连接活动服务失败，请稍后刷新。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        if response.status_code == 401 or isinstance(value, dict) and value.get('code') == 'GOTO_LOGIN':
            if not write and recover and self.context.cache is not None \
                    and self.context.cache.recover(self.session):
                self.session.headers['Referer'] = self.entry
                self._ensure_entry()
                return self.call(path, body, method=method, recover=False, base=base)
            raise ActivityError('活动身份需要恢复，请恢复共享账号登录。',
                                'ACTIVITY_LOGIN_REQUIRED', 401)
        if response.status_code != 200 or not isinstance(value, dict):
            raise ActivityError('官方响应格式异常，未确认操作结果。', 'UPSTREAM_FORMAT',
                                uncertain=write)
        if value.get('code') != 'SUCCESS':
            code = str(value.get('status') or value.get('code') or 'UPSTREAM_REJECTED')
            error = ActivityError(str(value.get('msg') or '官方暂未允许此操作')[:350], code, 409)
            error.official_code = code
            raise error
        return value.get('data')

    # -- DIY activity helpers -------------------------------------------------
    def diy_config(self, activity_id):
        data = self.call('/diyActivity/info/' + str(activity_id))
        if not isinstance(data, dict):
            raise ActivityError('官方活动配置格式异常。', 'CONFIG_CHANGED', 409)
        raw = data.get('activityPageConfigJson')
        try:
            if isinstance(raw, str):
                try:
                    page = json.loads(zlib.decompress(base64.b64decode(raw)))
                except (ValueError, zlib.error):
                    page = json.loads(raw)
            else:
                page = raw
        except (ValueError, TypeError) as error:
            raise ActivityError('官方活动页面配置无法解析。', 'CONFIG_CHANGED', 409) from error
        elements = []

        def collect(value):
            if isinstance(value, dict):
                if value.get('elementId'):
                    elements.append(value)
                for child in value.values():
                    collect(child)
            elif isinstance(value, list):
                for child in value:
                    collect(child)
        collect(page.get('pages') if isinstance(page, dict) else page)
        rules = ''
        for element in elements:
            if element.get('componentName') == 'activityRulesWindow':
                content = (element.get('pluginProps') or {}).get('content') or ''
                rules = html.unescape(re.sub(r'<[^>]+>', '\n', str(content))).strip()
        return {'raw': data, 'elements': elements, 'rules': rules,
                'play_methods': data.get('playMethodInfos') or []}

    @staticmethod
    def find_components(config, names):
        return [e for e in config['elements'] if e.get('componentName') in names]

    def diy_tasks(self, component_id):
        return self.call('/diyTask/list/' + str(component_id)) or []

    def diy_receive(self, task_id, *, before_submit):
        return self.call('/diyTask/receive', {'taskId': task_id}, method='POST',
                         write=True, before_submit=before_submit)

    def diy_remain(self, component_id):
        return self.call('/diyLottery/period/remain/' + str(component_id), method='POST')

    def diy_draw(self, component_id, *, before_submit, body=None):
        if body:
            return self.call('/diyLottery/lotterySafely', body, method='POST',
                             write=True, before_submit=before_submit)
        return self.call('/diyLottery/lotterySafely/' + str(component_id),
                         write=True, before_submit=before_submit)

    def diy_win_records(self):
        return self.call('/diyLottery/queryWinRecord', {'withStatus': 'true'}) or {'data': []}


def lingxi_auth_code(context):
    """Shared Lingxi authCode for this login, via the host token provider."""
    app = context.app
    provider = app.extensions.get('lingxi_token_provider') if app is not None else None
    if provider is not None:
        return provider.ensure(context.login_id)
    from features.lingxi.client import exchange_cookie, verify_token
    snapshot = _snapshot(context.provider)
    token = exchange_cookie(snapshot['cookie'])
    verify_token(token)
    return token


def lingxi_chat(context, payload, *, before_send=None, timeout=(10, 60)):
    """Send one Lingxi chat payload and collect text + cards from the SSE."""
    auth_code = lingxi_auth_code(context)
    if before_send is not None:
        before_send()
    texts, cards = [], []
    with requests.Session(impersonate='chrome') as client:
        try:
            response = client.post(CHAT_URL, json=payload, headers={
                'sdkAppkey': 'zgydAppSDK', 'Content-Type': 'application/json',
                'authtoken': auth_code, 'Referer': 'https://wx.10086.cn/',
                'Origin': 'https://wx.10086.cn/', 'Accept': 'text/event-stream',
                'Cache-Control': 'no-cache',
            }, timeout=timeout, http_version=CurlHttpVersion.V1_1,
                allow_redirects=False, stream=True)
        except RequestException as error:
            raise ActivityError('灵犀对话请求中断，结果待核实。', 'RESULT_UNCERTAIN',
                                uncertain=True) from error
        if response.status_code in (401, 403):
            raise ActivityError('灵犀登录信息已失效，请恢复共享账号登录。',
                                'ACTIVITY_LOGIN_REQUIRED', 401)
        if response.status_code != 200:
            raise ActivityError(f'灵犀聊天服务 HTTP {response.status_code}。', 'UPSTREAM_HTTP',
                                uncertain=True)
        for _event, raw in parse_sse(chat_lines(response)):
            if raw.strip() == '[DONE]':
                break
            try:
                item = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            if str(item.get('code')) in ('401', '403'):
                raise ActivityError('灵犀鉴权失败，请恢复共享账号登录。',
                                    'ACTIVITY_LOGIN_REQUIRED', 401)
            part = item.get('data')
            if not isinstance(part, dict):
                continue
            kind, content = part.get('type'), part.get('content')
            if kind == 'Txt' and isinstance(content, str):
                texts.append(content)
            elif kind in ('Bubble', 'Card') and isinstance(content, dict):
                cards.append(content)
    return {'text': '\n'.join(texts), 'cards': cards}


def activity_chat_payload(message, *, act_tag='', p_code='', entrance='', env_class=''):
    ext = {'screenState': '0', 'entranceType': entrance, 'envClass': env_class or entrance,
           'pCode': p_code, 'userAsk': message, 'messageType': 'recommend'}
    if act_tag:
        ext['actTag'] = act_tag
    return {
        'sessionId': secrets.token_hex(16), 'msg': message, 'type': 100,
        'requestId': secrets.token_hex(16), 'tokenId': '',
        'extInfo': {
            'callId': 'lingxi' + secrets.token_hex(13),
            'device': {'netType': '', 'osType': '', 'appVersion': '', 'phoneBrand': ''},
            'scene': {'brand': '', 'initPageUrl': '', 'latestPageUrl': '', 'pageTitle': '',
                      'pageType': '', 'ext': ext},
            'productExplain': [], 'orderExplain': [], 'location': {},
            'uiState': 'FullScreen',
        },
        'videoEnabled': True, 'inputType': 'Auto',
    }


SKIP_TASK_WORDS = ('邀请', '充值', '订购', '关注', '开通', '办理', '购买', '支付', '会员')


def diy_task_name(task):
    for key in ('name', 'taskName', 'title', 'taskTitle', 'desc', 'description'):
        if isinstance(task.get(key), str) and task[key]:
            return task[key]
    return ''


def finish_diy_tasks(session, component_id, *, before_submit):
    """Finish free UNDO diy tasks; verify by re-listing. Returns (done, left)."""
    tasks = session.diy_tasks(component_id)
    todo = [t for t in tasks if isinstance(t, dict) and t.get('taskStage') == 'UNDO'
            and not any(word in diy_task_name(t) for word in SKIP_TASK_WORDS)]
    done = 0
    for task in todo:
        session.call('/diyTask/finish/' + str(task['taskId']), method='POST',
                     write=True, before_submit=before_submit)
        done += 1
    if todo:
        tasks = session.diy_tasks(component_id)
    left = [t for t in tasks if isinstance(t, dict) and t.get('taskStage') == 'UNDO']
    return done, left


class DiyActivityClient:
    """Generic qwhdhub DIY activity: discover task/lottery components from
    the official page config at runtime, finish free tasks, optionally
    draw when the official remain counter shows chances."""

    def __init__(self, context, *, activity_id, entry=None, auto_draw=False):
        self.context = context
        self.activity_id = str(activity_id)
        self.auto_draw = auto_draw
        self.session = QwhdSession(
            context, entry=entry or f'{QWHD_BASE}/diy-client/{activity_id}')
        self._config = None
        self._components = None

    def connect(self):
        return self.session.connect()

    def _discover(self):
        if self._components is not None:
            return self._components
        config = self.session.diy_config(self.activity_id)
        self._config = config
        task_components, lottery_components = [], []
        for element in config['elements']:
            name = str(element.get('componentName') or '')
            element_id = element.get('elementId')
            if not element_id:
                continue
            if 'task' in name.lower() or name in ('taskGroup', 'diyTask'):
                task_components.append(str(element_id))
        # A DIY page can carry several play methods (newcomer gift,
        # sign-in, ...); only some are lotteries. Treating every
        # componentId as a draw component sends lotterySafely to a
        # non-lottery plugin, which the official side rejects with
        # 「插件不存在」. Prefer plays that carry lottery logic or a
        # lottery-flavoured name; fall back to all of them when no play
        # gives either signal (unknown layouts, e.g. coupon pages).
        # Task discovery keeps every component either way.
        all_components = []
        for play in config['play_methods']:
            method = play.get('actPlayMethod') or {}
            if not method.get('componentId'):
                continue
            component = str(method['componentId'])
            all_components.append(component)
            if component not in task_components:
                task_components.append(component)
            name = str(method.get('name') or '')
            if play.get('actLotteryLogicInfo') or any(
                    word in name for word in
                    ('抽奖', '转盘', '翻牌', '砸蛋', '金蛋', '摇一摇', '幸运')):
                lottery_components.append(component)
        if not lottery_components:
            lottery_components = all_components
        self._components = (list(dict.fromkeys(task_components)),
                            list(dict.fromkeys(lottery_components)))
        return self._components

    def _all_tasks(self):
        task_components, _lottery = self._discover()
        rows = []
        for component in task_components:
            try:
                tasks = self.session.diy_tasks(component)
            except ActivityError:
                continue
            for task in tasks if isinstance(tasks, list) else []:
                if isinstance(task, dict) and task.get('taskId') is not None:
                    rows.append((component, task))
        return rows

    def observe(self):
        rows = self._all_tasks()
        _tasks, lottery = self._discover()
        undo = [(c, t) for c, t in rows if t.get('taskStage') == 'UNDO']
        remain = None
        for component in lottery:
            try:
                data = self.session.diy_remain(component) or {}
            except ActivityError:
                continue
            if isinstance(data, dict) and isinstance(data.get('remain'), int):
                remain = data['remain']
                break
        names = '、'.join(diy_task_name(t) or str(t['taskId']) for _c, t in undo[:8])
        return {'done': not undo, 'eligible': True,
                'summary': f'待做任务{len(undo)}个' if undo else '任务已全部完成',
                'fields': {'任务总数': len(rows), '待做任务': names or '—',
                           '抽奖剩余次数': remain if remain is not None else '—',
                           '活动规则': (self._config or {}).get('rules', '')[:200] or '—'},
                'remaining': remain, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        rows = self._all_tasks()
        done = 0
        for _component, task in rows:
            if task.get('taskStage') != 'UNDO':
                continue
            if any(word in diy_task_name(task) for word in SKIP_TASK_WORDS):
                continue
            self.session.call('/diyTask/finish/' + str(task['taskId']), method='POST',
                              write=True, before_submit=before_submit)
            done += 1
        prizes, messages = [], []
        if done:
            messages.append(f'已完成{done}个免费任务')
        _tasks, lottery = self._discover()
        if kind == 'draw' or (kind == 'action' and self.auto_draw):
            post_form = set()
            for component in lottery:
                data = self.session.diy_remain(component) or {}
                remain = data.get('remain') if isinstance(data, dict) else None
                for _ in range(min(remain or 0, 5)):
                    body = ({'componentId': component,
                             'activityId': self.activity_id}
                            if component in post_form else None)
                    try:
                        drawn = self.session.diy_draw(
                            component, before_submit=before_submit, body=body)
                    except ActivityError as error:
                        if error.code == 'NOT_WON':
                            messages.append('抽奖未中奖，已停止')
                            break
                        # 「插件不存在」 means the official side never ran
                        # the draw (no chance spent), so it is safe to
                        # retry once in the POST-body form some plugins
                        # require, then to skip a component that is not
                        # a lottery at all. Uncertain results are never
                        # retried.
                        if '插件不存在' not in str(error) or error.uncertain:
                            raise
                        if component in post_form:
                            messages.append('已跳过一个非抽奖组件（官方提示插件不存在）')
                            break
                        try:
                            drawn = self.session.diy_draw(
                                component, before_submit=before_submit,
                                body={'componentId': component,
                                      'activityId': self.activity_id})
                        except ActivityError as post_error:
                            if post_error.code == 'NOT_WON':
                                messages.append('抽奖未中奖，已停止')
                                break
                            if '插件不存在' in str(post_error) \
                                    and not post_error.uncertain:
                                messages.append(
                                    '已跳过一个非抽奖组件（官方提示插件不存在）')
                                break
                            raise
                        post_form.add(component)
                    rows_drawn = drawn if isinstance(drawn, list) else []
                    name = rows_drawn[0].get('prizeName') if rows_drawn and isinstance(rows_drawn[0], dict) else ''
                    if not name:
                        messages.append('抽奖未中奖，已停止')
                        break
                    prizes.append({'name': str(name), 'status': '已中奖'})
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '无可自动完成的免费任务。',
                'prizes': prizes, 'observation': observation}


def parse_diy_entry(value):
    """(activity_id, entry_url) from a user-configured official DIY entry.

    Accepts a bare activity id or an https://wx.10086.cn/qwhdhub/
    diy-client/<id> URL (query kept, e.g. A_C_CODE). Returns (None, '')
    for anything else so callers can report the blocker instead of
    guessing an endpoint.
    """
    text = str(value or '').strip()
    if re.fullmatch(r'\d{6,}', text):
        return text, f'{QWHD_BASE}/diy-client/{text}'
    match = re.fullmatch(
        r'https://wx\.10086\.cn/qwhdhub/diy-client/(\d{6,})(?:\?[^\s#]*)?',
        text)
    if match:
        return match[1], text
    return None, ''


class ConfigurableDiyClient:
    """DIY activity whose official entry is not publicly documented.

    The entry URL is a user setting (``entry_url``); once configured the
    task/lottery components are discovered from the official page config
    at runtime exactly like DiyActivityClient. Until then every run
    fails loudly with the blocker — never a fabricated success.
    """

    def __init__(self, context, *, title):
        self.context = context
        self.title = title
        settings = getattr(context, 'settings', {}) or {}
        activity_id, entry = parse_diy_entry(settings.get('entry_url'))
        self.activity_id, self.entry = activity_id, entry
        self.inner = None
        if activity_id:
            self.inner = DiyActivityClient(
                context, activity_id=activity_id, entry=entry,
                auto_draw=bool(settings.get('auto_draw', True)))

    def _require(self):
        if self.inner is None:
            raise ActivityError(
                f'{self.title}官方入口未配置：公开渠道未查到该活动协议，'
                '请在本页「自动设置」填入官方活动页链接'
                '（wx.10086.cn/qwhdhub/diy-client/…）后手动运行确认；'
                '配置前不会自动执行，也不会记为完成。',
                'ENTRY_NOT_CONFIGURED', 409)
        return self.inner

    def connect(self):
        return self._require().connect()

    def observe(self):
        return self._require().observe()

    def perform(self, kind, payload, before_submit):
        return self._require().perform(kind, payload, before_submit)


CANVAS_BASE = '/coc3/coc3-market-activity/cmpp-manage'


class CanvasActivityClient:
    """COC3 canvas lottery activity (cmpp-manage gateway).

    Official shape, verified against the public canvas layouts and the
    gateway's own responses: browse tasks via task/visit grant chances,
    lottery/residueLotteryCount reports them, lottery/lottery draws
    (success code 60000) and a won prize must be claimed with
    lottery/receivePrize carrying the lotteryRecord serial. An optional
    accumulate-sign task (task/getTaskSignInfo + task/sign) gates the
    daily draw for sign-in style canvases. Chances expire with the
    period, so drawing them is the default; a draw whose result is
    uncertain is never replayed by the scheduler.
    """

    def __init__(self, context, *, activity_id, channel, entry, referer,
                 wtac='', task_pages=None, task_names=None, sign_task_id=None,
                 page_visit=None, scene=1, pause=3.0):
        self.context = context
        self.activity_id = int(activity_id)
        self.channel = channel
        self.referer = referer
        self.wtac = wtac or (channel + '_')
        self.task_pages = dict(task_pages or {})
        self.task_names = dict(task_names or {})
        self.sign_task_id = sign_task_id
        self.page_visit = page_visit
        self.scene = scene
        self.pause = pause
        self.session = Coc3Session(context, entry=entry)
        self._state = None

    def connect(self):
        return self.session.connect()

    def _post(self, path, body=None, *, write=False, before_submit=None,
              accept_codes=()):
        return self.session.post(CANVAS_BASE + path, body or {}, write=write,
                                 before_submit=before_submit,
                                 accept_codes=accept_codes)

    def _remain(self):
        data = self._post('/lottery/residueLotteryCount',
                          {'activityId': self.activity_id},
                          accept_codes=('60000',))
        if isinstance(data, dict):
            for key in ('remainNum', 'residueCount', 'residueLotteryCount',
                        'count', 'num'):
                if key in data:
                    data = data[key]
                    break
            else:
                data = 0
        try:
            return max(0, int(data or 0))
        except (TypeError, ValueError):
            return 0

    def _tasks(self):
        if not self.task_pages:
            return []
        data = self._post('/task/getTaskList',
                          {'taskIdList': list(self.task_pages),
                           'scene': self.scene, 'moduleSource': 0,
                           'queryType': 0}) or {}
        rows = data.get('taskQueryTimeVOS') if isinstance(data, dict) else []
        return [row for row in rows or [] if isinstance(row, dict)]

    @staticmethod
    def _todo(tasks):
        todo = []
        for task in tasks:
            try:
                done = int(task.get('completedNum') or 0)
                total = int(task.get('totalNum') or 1)
            except (TypeError, ValueError):
                continue
            if done < total:
                todo.append(task)
        return todo

    def _sign_info(self):
        if not self.sign_task_id:
            return {}
        return self._post('/task/getTaskSignInfo',
                          {'taskId': self.sign_task_id, 'needLimit': 0}) or {}

    def _load(self):
        self._state = {'remain': self._remain(), 'tasks': self._tasks(),
                       'sign': self._sign_info()}
        return self._state

    def _signed(self, state):
        return state['sign'].get('signToday') in (True, 1, '1')

    def observe(self):
        state = self._load()
        todo = self._todo(state['tasks'])
        fields = {'抽奖剩余次数': state['remain'],
                  '待做浏览任务': '、'.join(
                      self.task_names.get(int(t['taskId']), str(t['taskId']))
                      for t in todo if str(t.get('taskId', '')).isdigit()) or '—'}
        if self.sign_task_id:
            fields['本月累计签到'] = state['sign'].get('accumulateCount', '—')
            fields['今日签到'] = '已签' if self._signed(state) else '未签'
        done = not todo and state['remain'] == 0
        if self.sign_task_id:
            done = done and self._signed(state)
        return {'done': done, 'eligible': True,
                'summary': f"抽奖机会{state['remain']}次，待做任务{len(todo)}个",
                'fields': fields, 'remaining': state['remain'], 'prizes': []}

    def _visit(self, payload, before_submit):
        data = self._post('/task/visit', payload, write=True,
                          before_submit=before_submit)
        if isinstance(data, str) and '频繁' in data and self.pause:
            time.sleep(12)
            data = self._post('/task/visit', payload, write=True,
                              before_submit=before_submit)
        return data

    def _draw_all(self, before_submit, limit=5):
        prizes, messages = [], []
        for _ in range(limit):
            if self._remain() <= 0:
                break
            try:
                data = self._post('/lottery/lottery', {
                    'activityId': self.activity_id, 'channelNo': self.channel,
                    'referer': self.referer, 'wtAc': self.wtac,
                    'wtAcId': str(uuid.uuid4()), 'manualReceive': True,
                }, write=True, before_submit=before_submit,
                    accept_codes=('60000',)) or {}
            except ActivityError as error:
                if str(getattr(error, 'official_code', '')) in (
                        '-61004', '-18106'):
                    messages.append('官方确认当前无抽奖机会或未达资格')
                    break
                raise
            if not isinstance(data, dict):
                raise ActivityError('官方抽奖回执格式异常，未重复提交。',
                                    'RESULT_UNCERTAIN', 409, uncertain=True)
            sale = data.get('activitySales') or {}
            name = str(sale.get('salesUnitName') or sale.get('showName') or '')
            record = str(data.get('lotteryRecord') or '')
            if not name or name == '未中奖':
                messages.append('抽奖未中奖')
            else:
                status = '已中奖'
                if record:
                    try:
                        self._post('/lottery/receivePrize', {
                            'activityType': 3, 'channelNo': self.channel,
                            'referer': self.referer,
                            'serialNumbers': [record], 'wtAc': self.wtac,
                            'wtAcId': str(uuid.uuid4()),
                        }, write=True, before_submit=before_submit,
                            accept_codes=('60000',))
                        status = '已领取'
                    except ActivityError:
                        status = '待领取（请在官方活动页核对）'
                prizes.append({'name': name, 'status': status})
                messages.append(f'抽中{name}')
            if self.pause:
                time.sleep(min(self.pause, 2))
        return prizes, messages

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        if kind == 'action':
            if self.page_visit:
                channel, page = self.page_visit
                try:
                    self._visit({'channelCode': channel, 'visitUrl': page},
                                before_submit)
                except ActivityError as error:
                    if error.uncertain:
                        raise
                    messages.append('活动页访问上报未通过，继续核对任务')
            state = self._load()
            if self.sign_task_id and not self._signed(state):
                try:
                    self._post('/task/sign', {'taskId': self.sign_task_id},
                               write=True, before_submit=before_submit)
                    messages.append('今日签到完成')
                except ActivityError as error:
                    if str(getattr(error, 'official_code', '')) == '-1108' \
                            or '已' in str(error):
                        messages.append('官方确认今日已签到')
                    elif error.uncertain:
                        raise
                    else:
                        messages.append(f'签到未通过：{error}')
            for task in self._todo(self._tasks()):
                task_id = int(task['taskId'])
                data = self._visit(
                    {'channelCode': self.channel,
                     'visitUrl': self.task_pages.get(task_id, self.referer),
                     'taskId': task_id}, before_submit)
                if isinstance(data, str) and data:
                    messages.append(
                        f"{self.task_names.get(task_id, task_id)}：{data}")
                else:
                    messages.append(
                        f"已完成{self.task_names.get(task_id, '浏览任务')}")
                if self.pause:
                    time.sleep(self.pause)
            if self.context.settings.get('auto_draw', True):
                drawn, notes = self._draw_all(before_submit)
                prizes.extend(drawn)
                messages.extend(notes)
        elif kind == 'draw':
            drawn, notes = self._draw_all(before_submit)
            prizes.extend(drawn)
            messages.extend(notes)
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '本期已完成。',
                'prizes': prizes, 'observation': observation}


class QwhdLotteryClient:
    """qwhdhub dedicated lottery pages (golden eggs / flip card family).

    Same realm as check-in but bound to the activity's own session scope
    so sessions never cross activities. Browse tasks come from
    /task/list and finish via /task/finish/{id}; chances are read from
    /redeem/getUserChance and /lottery/remain, and spent through
    /lottery/lotterySafely. Paid/invite/order tasks are never finished.

    Turntable pages may not expose /task/list or /redeem/getUserChance
    and use POST /lottery/remain + GET /lottery/lotterySafely instead;
    those opt in via tolerant_tasks/remain_method/draw_method, leaving
    the golden-eggs/flip-card defaults untouched. With tolerant_tasks
    the two optional reads degrade to no tasks/no chance and remain is
    authoritative (a dead session still surfaces from remain).
    """

    def __init__(self, context, *, entry, scope, tolerant_tasks=False,
                 remain_method='GET', draw_method='POST'):
        self.context = context
        self.session = QwhdSession(context, entry=entry, scope=scope)
        self.tolerant_tasks = tolerant_tasks
        self.remain_method = remain_method
        self.draw_method = draw_method
        self._state = None

    def connect(self):
        return self.session.connect()

    @staticmethod
    def _count(data):
        if isinstance(data, (int, float)):
            return int(data)
        if isinstance(data, str) and data.strip().isdigit():
            return int(data)
        if isinstance(data, dict):
            for key in ('chance', 'remain', 'remainTimes', 'count', 'num',
                        'userChance', 'lotteryChance'):
                value = QwhdLotteryClient._count(data.get(key))
                if value is not None:
                    return value
        return None

    def _optional(self, path):
        try:
            return self.session.call(path)
        except ActivityError:
            if not self.tolerant_tasks:
                raise
            return None

    def _load(self):
        tasks = self._optional('/task/list') or []
        if isinstance(tasks, dict):
            tasks = tasks.get('list') or tasks.get('tasks') or []
        chance = self._count(self._optional('/redeem/getUserChance'))
        remain = self._count(self.session.call(
            '/lottery/remain', method=self.remain_method))
        self._state = {'tasks': [t for t in tasks if isinstance(t, dict)],
                       'chance': chance, 'remain': remain}
        return self._state

    @staticmethod
    def _todo(state):
        return [t for t in state['tasks']
                if str(t.get('taskStage') or t.get('status') or 'UNDO')
                in ('UNDO', '0', 'unfinish', 'UNFINISH')
                and not any(word in diy_task_name(t)
                            for word in SKIP_TASK_WORDS)]

    def observe(self):
        state = self._load()
        todo = self._todo(state)
        chances = state['remain'] if state['remain'] is not None \
            else state['chance']
        return {'done': not todo and not chances, 'eligible': True,
                'summary': f"抽奖机会{chances or 0}次，待做任务{len(todo)}个",
                'fields': {'抽奖剩余次数': chances if chances is not None else '—',
                           '待做免费任务': len(todo)},
                'remaining': chances, 'prizes': []}

    def _draw(self, before_submit):
        prizes, messages = [], []
        for _ in range(10):
            state = self._load()
            chances = state['remain'] if state['remain'] is not None \
                else state['chance']
            if not chances:
                break
            try:
                data = self.session.call('/lottery/lotterySafely',
                                         method=self.draw_method, write=True,
                                         before_submit=before_submit)
            except ActivityError as error:
                if error.code == 'NOT_WON' or '未中' in str(error):
                    messages.append('抽奖未中奖，已停止')
                    break
                raise
            name = ''
            if isinstance(data, dict):
                name = str(data.get('prizeName') or data.get('name') or '')
            elif isinstance(data, list) and data and isinstance(data[0], dict):
                name = str(data[0].get('prizeName') or '')
            if not name:
                messages.append('抽奖未中奖，已停止')
                break
            prizes.append({'name': name, 'status': '已中奖'})
            messages.append(f'抽中{name}')
        return prizes, messages

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        if kind == 'action':
            state = self._state or self._load()
            done = 0
            for task in self._todo(state):
                task_id = task.get('taskId') or task.get('id')
                if task_id is None:
                    continue
                try:
                    self.session.call('/task/finish/' + str(task_id),
                                      method='POST', write=True,
                                      before_submit=before_submit)
                    done += 1
                except ActivityError as error:
                    if error.uncertain:
                        raise
                    messages.append('一个任务未通过官方确认，已跳过')
            if done:
                messages.append(f'已完成{done}个免费任务')
            if self.context.settings.get('auto_draw', True):
                drawn, notes = self._draw(before_submit)
                prizes.extend(drawn)
                messages.extend(notes)
        elif kind == 'draw':
            drawn, notes = self._draw(before_submit)
            prizes.extend(drawn)
            messages.extend(notes)
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '本期已完成。',
                'prizes': prizes, 'observation': observation}
