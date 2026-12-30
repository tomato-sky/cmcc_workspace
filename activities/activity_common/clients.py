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
    if (not isinstance(value, dict) or not isinstance(value.get('cookie'), str)
            or not re.search(r'(?i)(?:^|;)\\s*JSESSIONID=', value['cookie'])
            or not re.fullmatch(r'1[3-9]\\d{9}', str(value.get('phone', '')))):
        raise ActivityError('共享 APP 登录不可用，请在账号管理重新登录。', 'APP_LOGIN_REQUIRED', 401)
    return {**value, 'profile': dict(value.get('profile') or {})}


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
        self.snapshot = _snapshot(self.context.provider)
        snapshot = {**self.snapshot, 'id': self.context.login_id}
        session = self.session_factory()
        self.session = session
        session.headers.update({'User-Agent': APP_UA, 'Origin': COC3_ORIGIN,
                                'Referer': self.entry, 'Accept': 'application/json'})
        try:
            if self.context.cache is None:
                self._login(session, snapshot)
            else:
                self.context.cache.connect(SESSION_SCOPE, snapshot, session,
                                           lambda: self._login(session, snapshot),
                                           headers=('phone',))
            yield self
            if self.context.cache is not None:
                self.context.cache.sync(session)
        except RequestException as error:
            raise ActivityError('连接官方活动服务失败，请稍后重试。', 'UPSTREAM_NETWORK') from error
        finally:
            session.close()
            self.session = None

    def _raw(self, session, method, path, *, login=False, **kwargs):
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
        if code not in ('0', '200', ''):
            message = str(value.get('message') or value.get('msg') or '官方暂未允许此操作')[:200]
            error = ActivityError(message, code or 'UPSTREAM_REJECTED', 409)
            error.official_code = code
            raise error
        return value.get('data')

    def request(self, method, path, *, write=False, before_submit=None, **kwargs):
        if write and before_submit is not None:
            before_submit()
        try:
            return self._raw(self.session, method, path, **kwargs)
        except ActivityError as error:
            if (not write and error.code == 'SESSION_EXPIRED' and self.context.cache is not None
                    and self.context.cache.recover(self.session)):
                return self._raw(self.session, method, path, **kwargs)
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
        match = re.search(r"var\\s+loginPath\\s*=\\s*['\"]([^'\"]+)['\"]", page.text)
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
        snapshot = _snapshot(self.context.provider)
        self.snapshot = snapshot
        client = self.auth.session_factory()
        self.session = client
        client.headers.update({'User-Agent': APP_UA, 'Origin': QWHD_ORIGIN, 'Referer': self.entry})
        try:
            try:
                if self.context.cache is None:
                    self._authenticate(client, snapshot)
                else:
                    self.context.cache.connect(self.scope, {**snapshot, 'id': self.context.login_id},
                                               client, lambda: self._authenticate(client, snapshot))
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
        for play in config['play_methods']:
            method = play.get('actPlayMethod') or {}
            if method.get('componentId'):
                lottery_components.append(str(method['componentId']))
                if str(method['componentId']) not in task_components:
                    task_components.append(str(method['componentId']))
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
            for component in lottery:
                data = self.session.diy_remain(component) or {}
                remain = data.get('remain') if isinstance(data, dict) else None
                for _ in range(min(remain or 0, 5)):
                    try:
                        drawn = self.session.diy_draw(component, before_submit=before_submit)
                    except ActivityError as error:
                        if error.code == 'NOT_WON':
                            messages.append('抽奖未中奖，已停止')
                            break
                        raise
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
