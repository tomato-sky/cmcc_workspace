"""咪咕音乐每日任务 protocol client.

Protocol facts were reimplemented from the MIT-licensed caiyun project
(3238614968/caiyun): cloud Authorization -> querySpecToken(012008) ->
token-validate -> pacmtoken session, V005 signing, and the act-task /
act-jbzx endpoints.  No code was copied.  The pacmtoken session is kept in
the credential cache (scope ``migu-music``), never in activity state/logs.
"""
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import re
import struct
import time
import uuid
from urllib.parse import urlencode

from activities.activity_common.base import ActivityError
from activities.cloud_tasks.ai_helper import CloudAiClient
from features.checkin.client import CheckinError
from recharge.cmcc import SHANGHAI
from workspace.feature_runtime import feature_running
from workspace.http_transport import RequestException, requests

BASE = 'https://app.c.nf.migu.cn'
SPEC_TOKEN_URL = ('https://orches.yun.139.com/orchestration/auth-rebuild/'
                  'token/v1.0/querySpecToken')
SCOPE = 'migu-music'
ACTIVITY_ID = 'MAC_KF_CBH_JBZX'
TICKET_SOURCE = '012008'
H5_SOURCE = '220029'
CERT_PREFIX = '308202333082019ca00302010202044d'
SECURITY_KEY = b'ccTWaprX2aWmTIgA'
AUTH_UA = ('Mozilla/5.0 (Linux; Android 13; 23049RAD8C Build/TKQ1.221114.001; wv) '
           'AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 '
           'Chrome/108.0.5359.128 Mobile Safari/537.36 MCloudApp/13.2.5 '
           'AppLanguage/zh-CN')
MIGU_UA = ('Mozilla/5.0 (Linux; U; Android 13; zh-cn; 23049RAD8C '
           'Build/TKQ1.221114.001) AppleWebKit/533.1 Mobile Safari/533.1')
REPORT_TASKS = ('qsq', 'zyd-sign', 'noon-check', 'night-check')
SONG_THRESHOLDS = {'SONG_1': 30000, 'SONG_2': 180000, 'SONG_3': 300000,
                   'SONG_4': 600000, 'SONG_5': 900000, 'SONG_6': 1200000,
                   'SONG_7': 1800000}

SPEC = {
    'id': 'migu-music', 'title': '咪咕音乐', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '完成今日任务'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '复用云盘凭据换票，不保存咪咕密码；饭点/晚安打卡只在官方时间窗提交，'
            '听歌时长默认不上报。',
    'extra_settings': {
        'song_minutes': ('int', 0, '听歌目标分钟（0=只领已达标奖励，上限30）'),
    },
    'own_scopes': (SCOPE,),
}

_MD5_K = [
    0xd76aa478, 0xe8c7b756, 0x242070db, 0xc1bdceee, 0xf57c0faf, 0x4787c62a,
    0xa8304613, 0xfd469501, 0x698098d8, 0x8b44f7af, 0xffff5bb1, 0x895cd7be,
    0x6b901122, 0xfd987193, 0xa679438e, 0x49b40821, 0xf61e2562, 0xc040b340,
    0x265e5a51, 0xe9b6c7aa, 0xd62f105d, 0x02441453, 0xd8a1e681, 0xe7d3fbc8,
    0x21e1cde6, 0xc33707d6, 0xf4d50d87, 0x455a14ed, 0xa9e3e905, 0xfcefa3f8,
    0x676f02d9, 0x8d2a4c8a, 0xfffa3942, 0x8771f681, 0x6d9d6122, 0xfde5380c,
    0xa4beea44, 0x4bdecfa9, 0xf6bb4b60, 0xbebfbc70, 0x289b7ec6, 0xeaa127fa,
    0xd4ef3085, 0x04881d05, 0xd9d4d039, 0xe6db99e5, 0x1fa27cf8, 0xc4ac5665,
    0xf4292244, 0x432aff97, 0xab9423a7, 0xfc93a039, 0x655b59c3, 0x8f0ccc92,
    0xffeff47d, 0x85845dd1, 0x6fa87e4f, 0xfe2ce6e0, 0xa3014314, 0x4e0811a1,
    0xf7537e82, 0xbd3af235, 0x2ad7d2bb, 0xeb86d391,
]
_MD5_S = ([7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4
          + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4)


def migu_encode(plain):
    raw = plain.encode('utf-8') if isinstance(plain, str) else bytes(plain)
    return bytes((byte + SECURITY_KEY[i % len(SECURITY_KEY)]) & 0xff
                 for i, byte in enumerate(raw)).hex().upper()


def migu_sign(data, key=CERT_PREFIX):
    """V005 variant MD5: z-transformed blocks, 0x80 pad, no length trailer."""
    if isinstance(data, str):
        data = data.encode('utf-8')
    payload = data + key.encode('ascii')[:32]
    state = [0x67452301, 0x10325476, 0x98badcfe, 0xefcdab89]
    z = 0x7a
    for offset in range(0, len(payload), 64):
        chunk = payload[offset:offset + 64]
        block = bytearray(64)
        for i, byte in enumerate(chunk):
            z = (z + 2 * byte + 1) & 0xff
            block[i] = z
        if len(chunk) < 64:
            block[len(chunk)] = 0x80
        words = struct.unpack('<16I', bytes(block))
        a, b, c, d = state
        for i in range(64):
            if i < 16:
                f, g = (b & c) | (~b & d), i
            elif i < 32:
                f, g = (d & b) | (~d & c), (5 * i + 1) % 16
            elif i < 48:
                f, g = b ^ c ^ d, (3 * i + 5) % 16
            else:
                f, g = c ^ (b | ~d), (7 * i) % 16
            f = (f + a + _MD5_K[i] + words[g]) & 0xffffffff
            shift = _MD5_S[i]
            rotated = ((f << shift) | (f >> (32 - shift))) & 0xffffffff
            a, d, c, b = d, c, b, (b + rotated) & 0xffffffff
        state = [(old + new) & 0xffffffff for old, new in zip(state, (a, b, c, d))]
    return struct.pack('<4I', *state).hex().upper()


def _int(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'\d+', value):
        return int(value)
    return None


def _session_expired(message):
    text = str(message)
    return any(word in text for word in
               ('未登录', '登录失效', '登录已过期')) or 'token失效' in text.lower()


class MiguMusicClient:
    def __init__(self, context, *, session_factory=None, cloud_ai_factory=None,
                 now=None):
        self.context = context
        self.session_factory = session_factory or (
            lambda: requests.Session(impersonate='chrome', default_headers=False))
        self.cloud_ai_factory = cloud_ai_factory
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.session = None
        self.snapshot = None
        self.offset = 0
        self._state = None

    @property
    def phone(self):
        return str((self.snapshot or {}).get('phone') or '')

    @property
    def device_id(self):
        seed = f'cmcc:migu:android:{self.context.login_id}:{self.phone}'
        return hashlib.sha256(seed.encode()).hexdigest()[:16]

    # -- session ----------------------------------------------------------
    def _cloud_authorization(self):
        if self.cloud_ai_factory is not None:
            client = self.cloud_ai_factory()
        else:
            recover = None
            if self.context.app is not None:
                recover = self.context.app.extensions.get('app_identity_recover')
            client = CloudAiClient(self.context.provider, self.context.cache,
                                   recover=recover)
        try:
            with client.connect():
                authorization = client.session.headers.get('Authorization', '')
        except CheckinError as error:
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain) from error
        if not authorization.startswith('Basic '):
            raise ActivityError('云盘凭据不可用，无法为咪咕音乐换票。',
                                'CLOUD_LOGIN_REQUIRED', 401)
        return authorization

    def _query_spec_token(self, authorization):
        session = self.session_factory()
        try:
            response = session.post(
                SPEC_TOKEN_URL,
                json={'account': self.phone, 'toSourceId': TICKET_SOURCE},
                headers={'Authorization': authorization,
                         'Content-Type': 'application/json',
                         'User-Agent': AUTH_UA, 'Accept': '*/*'},
                timeout=(10, 25), allow_redirects=False)
        except RequestException as error:
            raise ActivityError('咪咕换票出票失败，请稍后重试。',
                                'UPSTREAM_NETWORK') from error
        finally:
            session.close()
        if response.status_code != 200:
            raise ActivityError(f'咪咕换票出票 HTTP {response.status_code}。',
                                'UPSTREAM_HTTP')
        try:
            value = response.json()
        except (ValueError, TypeError) as error:
            raise ActivityError('咪咕换票响应格式异常。', 'UPSTREAM_FORMAT') from error
        data = value.get('data') if isinstance(value, dict) else None
        result = data.get('result') if isinstance(data, dict) else None
        outer = str(value.get('code')) if isinstance(value, dict) else ''
        inner = str(result.get('resultCode')) if isinstance(result, dict) else ''
        failed = lambda code: code not in ('', '0', '0000')
        if not isinstance(value, dict) or value.get('success') is not True \
                or failed(outer) or failed(inner):
            message = ''
            if isinstance(result, dict):
                message = str(result.get('resultDesc') or '')
            if not message and isinstance(value, dict):
                message = str(value.get('message') or '')
            code = '/'.join(part for part in (outer, inner) if part)
            raise ActivityError(f'统一认证出票失败（{code or "未知"}）：{message}'[:300],
                                'SPEC_TOKEN_REJECTED', 409)
        ticket = str(data.get('token') or '').strip() if isinstance(data, dict) else ''
        if not ticket or any(ch in ticket for ch in '\r\n;'):
            raise ActivityError('咪咕换票未返回有效票据。', 'UPSTREAM_FORMAT')
        return ticket

    def _initialize(self, authorization):
        for header in ('pacmtoken', 'uid', 'msisdn'):
            self.session.headers.pop(header, None)
        ticket = self._query_spec_token(authorization)
        data, headers = self._request(
            'GET', '/user/h5/token-validate/v3.0',
            query={'token': 'ANDT' + ticket, 'type': '2', 'sourceId': H5_SOURCE},
            write=True, return_headers=True)
        if not isinstance(data, dict):
            raise ActivityError('咪咕验票响应格式异常。', 'UPSTREAM_FORMAT')
        uid = str(data.get('userId') or data.get('uid') or '').strip()
        pacm = headers.get('pacmtoken') or str(data.get('pacmtoken') or '')
        msisdn = str(data.get('msisdn') or '')
        if not uid or uid == 'null' or not pacm:
            raise ActivityError('咪咕验票未返回完整会话。', 'UPSTREAM_FORMAT')
        if re.fullmatch(r'1\d{10}', msisdn) and msisdn != self.phone:
            raise ActivityError('咪咕验票账号与当前账号不一致，本次已停止。',
                                'ACCOUNT_MISMATCH', 409)
        self.session.headers.update({'pacmtoken': pacm, 'uid': uid,
                                     'msisdn': msisdn or self.phone})
        self._request('GET', '/act-task/join-activity', write=True,
                      allow_missing_data=True)
        return {'device_id': self.device_id, 'created_at': int(time.time())}

    @contextmanager
    def connect(self):
        snapshot = self.context.provider()
        if not isinstance(snapshot, dict) \
                or not re.fullmatch(r'1[3-9]\d{9}', str(snapshot.get('phone', ''))) \
                or not snapshot.get('cookie'):
            raise ActivityError('共享 APP 登录不可用，请在账号管理重新登录。',
                                'APP_LOGIN_REQUIRED', 401)
        self.snapshot = {**snapshot, 'id': self.context.login_id}
        authorization = self._cloud_authorization()
        session = self.session_factory()
        self.session = session
        try:
            initialize = lambda: self._initialize(authorization)
            if self.context.cache is None:
                initialize()
            else:
                self.context.cache.connect(
                    SCOPE, self.snapshot, session, initialize,
                    headers=('pacmtoken', 'uid', 'msisdn'))
                # Cached pacmtoken has no published expiry: probe once and
                # recover only on an explicit session-expired response.
                try:
                    self._request('GET', '/user/h5/user-info/v1.0')
                except ActivityError as error:
                    if not _session_expired(error):
                        raise
                    if not self.context.cache.recover(session):
                        raise
                    self._request('GET', '/act-task/join-activity', write=True,
                                  allow_missing_data=True)
            yield self
        finally:
            try:
                session.close()
            finally:
                self.session = None

    # -- transport ----------------------------------------------------------
    def _ce(self):
        uid = self.session.headers.get('uid', '')
        if not uid:
            return migu_encode(f'ip=127.0.0.1&deviceId={self.device_id}')
        return migu_encode(f'uid={uid}&ip=127.0.0.1&msisdn={self.phone}'
                           f'&deviceId={self.device_id}')

    def _request(self, method, path, *, query=None, body=None, raw_body=None,
                 write=False, before_submit=None, allow_missing_data=False,
                 return_headers=False):
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        if write and before_submit is not None:
            before_submit()
        query_string = urlencode(query or {})
        sign_url = path + ('?' + query_string if query_string else '')
        if raw_body is not None:
            body_bytes = raw_body.encode() if isinstance(raw_body, str) else raw_body
        elif body is not None:
            body_bytes = json.dumps(body, ensure_ascii=False,
                                    separators=(',', ':')).encode()
        else:
            body_bytes = b''
        timestamp = str(int(time.time() * 1000) + self.offset)
        ce = self._ce()
        headers = {
            'channel': '0146921', 'ua': 'Android_migu', 'mode': 'android',
            'appid': 'music', 'brand': 'Redmi', 'version': '8.9.6',
            'language': 'Chinese', 'os': 'Android', 'osversion': 'Android 13',
            'platform': '23049RAD8C', 'pkgname': 'cmccwm.mobilemusic',
            'buildid': '20261029174323', 'recommendstatus': '0', 'subchannel': '',
            'hwid': '', 'oaid': '', 'gsm': '', 'randomsessionkey': '000000',
            'verify': 'verify', 'mgm-network-type': '04',
            'mgm-network-operators': '04', 'mgm-network-standard': '01',
            'mgm-user-agent': '23049RAD8C', 'logid': timestamp, 'ce': ce,
            'token': '', 'timestamp': timestamp, 'signversion': 'V005',
            'deviceId': self.device_id, 'activityId': ACTIVITY_ID,
            'Accept': 'application/json', 'Accept-Language': 'zh-CN,zh;q=0.9',
            'User-Agent': MIGU_UA,
            'sign': migu_sign(sign_url.encode() + ce.encode()
                              + timestamp.encode() + body_bytes),
        }
        for name in ('pacmtoken', 'uid', 'msisdn'):
            if self.session.headers.get(name):
                headers[name] = self.session.headers[name]
        if body is not None or raw_body is not None:
            headers['Content-Type'] = 'application/json;charset=utf-8'
        try:
            response = self.session.request(
                method, BASE + sign_url, headers=headers,
                data=body_bytes if body_bytes else None,
                timeout=(10, 25), allow_redirects=False)
        except RequestException as error:
            raise ActivityError('官方结果暂未核实，请刷新查询。' if write
                                else '连接咪咕音乐服务失败，请稍后刷新。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        server_time = response.headers.get('timestamp')
        if server_time and str(server_time).isdigit():
            self.offset = int(server_time) - int(time.time() * 1000)
        if response.status_code != 200:
            raise ActivityError(f'咪咕音乐服务 HTTP {response.status_code}。',
                                'UPSTREAM_HTTP', uncertain=write)
        try:
            value = response.json()
        except (ValueError, TypeError) as error:
            raise ActivityError('咪咕音乐响应格式异常。', 'UPSTREAM_FORMAT',
                                uncertain=write) from error
        if not isinstance(value, dict) or not value.get('code'):
            raise ActivityError('咪咕音乐响应格式异常。', 'UPSTREAM_FORMAT',
                                uncertain=write)
        code = str(value['code'])
        if code != '000000':
            info = str(value.get('info') or '官方暂未允许此操作')[:300]
            status = 401 if _session_expired(info) else 409
            error = ActivityError(info, code, status, uncertain=write
                                  and code in ('500', '502', '503'))
            error.official_code = code
            raise error
        data = value.get('data')
        if data is None and not allow_missing_data:
            raise ActivityError('咪咕音乐响应缺少业务数据。', 'UPSTREAM_FORMAT',
                                uncertain=write)
        if return_headers:
            return data, response.headers
        return data

    # -- state --------------------------------------------------------------
    @staticmethod
    def _task_done(task):
        complete = _int(task.get('completeTime'))
        required = _int(task.get('needCompleteTime')) or 1
        if complete is None:
            raise ActivityError('咪咕任务缺少完成次数。', 'UPSTREAM_FORMAT', 409)
        return complete >= required

    def _sign_state(self):
        route = None
        try:
            route = self._request('GET', '/act-jbzx/new-user-receive/status')
        except ActivityError as error:
            if error.code != '200013':
                raise
        if isinstance(route, dict) and route.get('signTask') is False:
            return True, route
        status = self._request('GET', '/act-jbzx/sign/status')
        return False, status if isinstance(status, dict) else {}

    @staticmethod
    def _signed(new_user, status):
        if isinstance(status.get('isSign'), bool):
            return status['isSign']
        if new_user:
            current = _int(status.get('currentDay'))
            for day in status.get('days') or []:
                if isinstance(day, dict) and _int(day.get('day')) == current:
                    return _int(day.get('receiveStatus')) == 1
        raise ActivityError('咪咕签到查询缺少今日完成状态。',
                            'UPSTREAM_FORMAT', 409)

    def _load(self):
        tasks = self._request('GET', '/act-task/query-tasks')
        if not isinstance(tasks, list) or any(not isinstance(t, dict) for t in tasks):
            raise ActivityError('咪咕任务列表格式异常。', 'UPSTREAM_FORMAT', 409)
        new_user, sign = self._sign_state()
        song = self._request('GET', '/act-jbzx/song-task/v2.0')
        if not isinstance(song, dict) or _int(song.get('songTime')) is None \
                or not isinstance(song.get('tasks'), list):
            raise ActivityError('咪咕听歌状态格式异常。', 'UPSTREAM_FORMAT', 409)
        balance_data = self._request('GET', '/act-jbzx/ai-bean/query-available')
        balance = _int(balance_data.get('availableNum')) \
            if isinstance(balance_data, dict) else None
        if balance is None:
            raise ActivityError('咪咕查询缺少音符余额。', 'UPSTREAM_FORMAT', 409)
        self._state = {'tasks': tasks, 'new_user': new_user, 'sign': sign,
                       'song': song, 'balance': balance}
        return self._state

    def _pending(self, state):
        pending = []
        login = next((t for t in state['tasks'] if t.get('id') == 'xrrw'
                      or '登录即送' in str(t.get('taskName') or '')), None)
        if login is not None and not self._task_done(login):
            pending.append('登录即送')
        if not self._signed(state['new_user'], state['sign']):
            pending.append('新人礼签到' if state['new_user'] else '每日签到')
        hour = self.now().hour
        for task_id in REPORT_TASKS:
            task = next((t for t in state['tasks'] if t.get('id') == task_id), None)
            if task is None or self._task_done(task):
                continue
            if task_id == 'noon-check' and hour != 12:
                continue
            if task_id == 'night-check' and hour != 22:
                continue
            pending.append(str(task.get('taskName') or task_id))
        if any(isinstance(t, dict) and str(t.get('id', '')).startswith('SONG_')
               and _int(t.get('status')) == 1 for t in state['song']['tasks']):
            pending.append('听歌奖励领取')
        minutes = min(30, max(0, int(self.context.settings.get('song_minutes', 0))))
        if minutes and _int(state['song'].get('songTime')) < minutes * 60000 \
                and not all(_int(t.get('status')) == 2
                            for t in state['song']['tasks'] if isinstance(t, dict)):
            pending.append('听歌时长上报')
        return pending

    def observe(self):
        state = self._load()
        pending = self._pending(state)
        signed = self._signed(state['new_user'], state['sign'])
        song_minutes = _int(state['song'].get('songTime')) / 60000
        claimed = sum(1 for t in state['song']['tasks']
                      if isinstance(t, dict) and _int(t.get('status')) == 2)
        return {'done': not pending, 'eligible': True,
                'summary': f"待做{len(pending)}项" if pending else '今日任务已完成',
                'fields': {
                    'AI音符余额': state['balance'],
                    '签到通道': '新人礼' if state['new_user'] else '常规签到',
                    '今日签到': '已签' if signed else '待签',
                    '累计签到': state['sign'].get('signNum', '—'),
                    '听歌时长': f'{song_minutes:.1f}分钟',
                    '听歌奖励': f"已领{claimed}/{len(state['song']['tasks'])}档",
                    '待做任务': '、'.join(pending) or '—',
                },
                'remaining': len(pending), 'prizes': []}

    # -- actions --------------------------------------------------------------
    def perform(self, kind, payload, before_submit):
        state = self._load()
        messages, prizes = [], []
        balance_before = state['balance']

        login = next((t for t in state['tasks'] if t.get('id') == 'xrrw'
                      or '登录即送' in str(t.get('taskName') or '')), None)
        if login is not None and not self._task_done(login):
            self._request('GET', '/act-task/login-access', write=True,
                          before_submit=before_submit, allow_missing_data=True)
            messages.append('登录即送已提交')

        if not self._signed(state['new_user'], state['sign']):
            path = '/act-jbzx/new-user-receive' if state['new_user'] \
                else '/act-jbzx/sign'
            try:
                self._request('POST', path,
                              body={} if state['new_user'] else None,
                              raw_body=None if state['new_user'] else b'',
                              write=True, before_submit=before_submit,
                              allow_missing_data=True)
                messages.append('新人礼签到已提交' if state['new_user']
                                else '每日签到已提交')
            except ActivityError as error:
                if error.code != '200013':
                    raise
                messages.append('签到当前不在资格/时间范围，已跳过')

        hour = self.now().hour
        for task_id in REPORT_TASKS:
            task = next((t for t in state['tasks'] if t.get('id') == task_id), None)
            if task is None or self._task_done(task):
                continue
            if task_id == 'noon-check' and hour != 12:
                messages.append('饭点打卡待12:00–13:00执行')
                continue
            if task_id == 'night-check' and hour != 22:
                messages.append('晚安打卡待22:00–23:00执行')
                continue
            try:
                self._request('POST', '/act-task/task-report',
                              body={'taskId': task_id}, write=True,
                              before_submit=before_submit,
                              allow_missing_data=True)
                messages.append(f"{task.get('taskName') or task_id}已提交")
            except ActivityError as error:
                if error.code != '200013':
                    raise
                messages.append(f"{task.get('taskName') or task_id}不在开放时间，已跳过")

        song = state['song']
        minutes = min(30, max(0, int(self.context.settings.get('song_minutes', 0))))
        target = minutes * 60000
        if minutes and _int(song.get('songTime')) < target and not all(
                _int(t.get('status')) == 2 for t in song['tasks']
                if isinstance(t, dict)):
            duration = target - _int(song.get('songTime'))
            encoded = migu_encode(json.dumps(
                {'duration': duration, 'transactionId': str(uuid.uuid4())},
                separators=(',', ':')))
            self._request('POST', '/act-message/report/song-duration/v1',
                          raw_body=encoded, write=True,
                          before_submit=before_submit, allow_missing_data=True)
            messages.append(f'听歌时长已上报至{minutes}分钟目标')
            song = self._request('GET', '/act-jbzx/song-task/v2.0')

        claimed_notes = 0
        for task in song.get('tasks') or []:
            if not isinstance(task, dict) \
                    or not str(task.get('id', '')).startswith('SONG_') \
                    or _int(task.get('status')) != 1:
                continue
            try:
                reward = self._request(
                    'POST', '/act-jbzx/receive-task-rewards/v2.0',
                    body={'taskId': task['id']}, write=True,
                    before_submit=before_submit, allow_missing_data=True)
            except ActivityError as error:
                if error.code == '200002':
                    continue
                raise
            amount = _int(reward.get('aiBeanNum')) if isinstance(reward, dict) else None
            if amount:
                claimed_notes += amount
        if claimed_notes:
            messages.append(f'听歌奖励已领取{claimed_notes} AI音符')
            prizes.append({'name': '咪咕听歌奖励', 'status': '已领取',
                           'amount': claimed_notes, 'unit': 'AI音符',
                           'category': 'beans'})

        observation = self.observe()
        gained = observation['fields']['AI音符余额'] - balance_before
        if gained > 0 and not claimed_notes:
            prizes.append({'name': '咪咕音乐任务奖励', 'status': '已到账',
                           'amount': gained, 'unit': 'AI音符',
                           'category': 'beans'})
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日任务已完成，无需重复提交。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return MiguMusicClient(context)
