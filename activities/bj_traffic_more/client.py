"""北京流量越用越多 (service.bj.10086.cn traffic step-up, read-only).

The portal session uses a server-signed RSA unwrap for the session
key plus AES-ECB response encryption and a replay counter. Claiming
needs SMS confirmation on the official portal, so this module only
monitors eligibility/progress and never subscribes anything.
"""
import base64
from contextlib import contextmanager
import json
import re
import uuid

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import load_der_public_key

from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import big_net_ticket
from recharge.cmcc import APP_UA
from workspace.http_transport import RequestException, requests

ENTRY = 'https://service.bj.10086.cn/nwt/portal/trafficStepUp?channelName=jtApp'
BASE = 'https://service.bj.10086.cn'
PUBLIC_KEY_DER = (
    'MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA2N7RVdbGQZqR/f74gz3m7SIR'
    'wJB3VsqWUT2VoGfCabPTAO7/D5YyYvxWr6OisJCoy3EM0xksFaTfMWyre0X/BURj7eC6'
    'DNJNRKmNyw2rx3O1N3HMcKYE3tPtEtZhpZLveigUPHmKpaRVvL51wAGmMGwP85Sh+h+'
    'NWl95+GgcslhoZ4wYIG+JVJ0DbGKtprXeRWmEQ+aLd8lT06zQ+R+6KstkTdn8MSotx3/'
    'zt827i5gUYUaZ4pUd9I8q/r6miLR1baNfEVA7F1nNAXoc+a/RpkFscT/+myCqDtk9dbc9'
    '6Xgxm+MDP9kClOuECCDt62NA7+9HHzWL0+NWIuCkZFHXCwIDAQAB')

SPEC = {
    'id': 'bj-traffic-more', 'title': '北京流量越用越多', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '查询阶梯进度'},
    'default_enabled': True, 'start_time': '08:15', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '北京移动', 'provinces': ('911',)},
    'note': '仅限北京移动号码；只读监测阶梯资格与用量，领取需在官方门户短信确认，'
            '本模块不代办订购。',
    'extra_settings': {}, 'own_scopes': (),
}


def _aes_ecb(key, data, *, encrypt=True):
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    ctx = cipher.encryptor() if encrypt else cipher.decryptor()
    return ctx.update(data) + ctx.finalize()


def _public_unwrap(value, public):
    numbers = public.public_numbers()
    width = (public.key_size + 7) // 8
    ciphertext = base64.b64decode(value, validate=True)
    if not ciphertext or len(ciphertext) % width:
        raise ValueError('bad cipher length')
    result = bytearray()
    for offset in range(0, len(ciphertext), width):
        encoded = int.from_bytes(ciphertext[offset:offset + width], 'big')
        if encoded >= numbers.n:
            raise ValueError('cipher out of range')
        block = pow(encoded, numbers.e, numbers.n).to_bytes(width, 'big')
        separator = block.index(b'\x00', 2)
        if block[:2] != b'\x00\x01' or separator < 10 \
                or block[2:separator] != b'\xff' * (separator - 2):
            raise ValueError('bad type-1 padding')
        result.extend(block[separator + 1:])
    return result.decode('utf-8')


def session_crypto(keys):
    public = load_der_public_key(base64.b64decode(PUBLIC_KEY_DER))
    pem = _public_unwrap(keys.get('publicKey'), public).strip('"')
    session_key = load_der_public_key(base64.b64decode(pem)) \
        if re.fullmatch(r'[A-Za-z0-9+/=]+', pem) else None
    if session_key is None:
        raise ActivityError('北京流量活动会话密钥格式不正确。', 'UPSTREAM_FORMAT')
    symmetric = _public_unwrap(keys.get('keyCipher'), public).encode()
    if len(symmetric) not in (16, 24, 32):
        raise ActivityError('北京流量活动会话密钥格式不正确。', 'UPSTREAM_FORMAT')
    encrypted = base64.b64encode(
        session_key.encrypt(symmetric, asym_padding.PKCS1v15())).decode()
    return symmetric, encrypted


class BjTrafficMoreClient:
    def __init__(self, context):
        self.context = context
        self.session = None
        self._data = None

    @contextmanager
    def connect(self):
        _snapshot, ticket = big_net_ticket(
            self.context, source_id='026049', url=ENTRY)
        session = requests.Session(impersonate='chrome')
        self.session = session
        session.headers.update({'User-Agent': APP_UA, 'Referer': ENTRY,
                                'Origin': BASE, 'Accept': 'application/json'})
        try:
            try:
                login = session.post(
                    BASE + '/nwt/sso/touchLogin',
                    params={'BJJTNToken': ticket, 'channelName': '',
                            'authType': '', 'backUrl': ENTRY},
                    timeout=(10, 25), allow_redirects=False).json()
                access = login.get('access_token') if isinstance(login, dict) else None
                if not access:
                    raise ActivityError('北京流量活动未建立会话，账号可能非北京移动。',
                                        'INELIGIBLE', 409)
                session.headers['Authorization'] = 'bearer ' + access
                keys = session.post(BASE + '/nwt/portal-bff/api/keys/v1.0/get',
                                    timeout=(10, 25),
                                    allow_redirects=False).json()
                symmetric, encrypted_key = session_crypto(keys)
                padder = sym_padding.PKCS7(128).padder()
                replay = _aes_ecb(symmetric, padder.update(b'0')
                                  + padder.finalize())
                response = session.post(
                    BASE + '/nwt/portal-bff/api/mPersonBusi/v1.0/InitJJGProductDate',
                    headers={'X-DATA-TOKEN': encrypted_key,
                             'X-REPLAY-VERSION': base64.b64encode(replay).decode(),
                             'traceId': uuid.uuid1().hex},
                    timeout=(10, 25), allow_redirects=False)
                text = response.text.strip().strip('"')
                raw = base64.b64decode(text, validate=True)
                plain = _aes_ecb(symmetric, raw, encrypt=False)
                unpadder = sym_padding.PKCS7(128).unpadder()
                result = json.loads(unpadder.update(plain) + unpadder.finalize())
            except (RequestException, ValueError) as error:
                raise ActivityError('北京流量阶梯查询失败，请稍后重试。',
                                    'UPSTREAM_NETWORK') from error
            if not isinstance(result, dict) or result.get('success') is not True \
                    or not isinstance(result.get('data'), dict):
                raise ActivityError('北京流量阶梯查询未成功。', 'UPSTREAM_FORMAT')
            self._data = result['data']
            yield self
        finally:
            session.close()
            self.session = None

    def observe(self):
        data = self._data or {}
        code = str(data.get('resultCode', ''))
        if code in ('99', '88'):
            return {'done': True, 'eligible': code != '99',
                    'summary': '当前不满足阶梯活动资格' if code == '99'
                               else '阶梯活动尚未开启',
                    'fields': {}, 'remaining': None, 'prizes': []}
        fields = {
            '本月活动用量': f"{data.get('dou', '—')}GB",
            '任务用量门槛': f"{data.get('renwuLL', '—')}GB",
            '本月任务': '已领取' if data.get('renwuState') == '00' else '未领取（需官方短信确认）',
            '一阶奖励': '已解锁' if data.get('yiJieState') == '00' else '未解锁',
            '二阶奖励': '已解锁' if data.get('erJieState') == '00' else '未解锁',
            '历史奖励': f"{len(data.get('historyReward') or {})}条",
        }
        return {'done': True, 'eligible': True,
                'summary': '阶梯进度已更新（只读监测）', 'fields': fields,
                'remaining': None, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        observation = self.observe()
        return {'done': True,
                'message': '阶梯进度已查询；领取需在官方门户短信确认，本模块不代办。',
                'prizes': [], 'observation': observation}


def make_client(context):
    return BjTrafficMoreClient(context)
