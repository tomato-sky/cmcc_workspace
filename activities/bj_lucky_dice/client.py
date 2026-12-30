"""北京幸运摇色子 (h5.bj.10086.cn ActFlowDice2611).

Each signed request carries a fresh 16-hex AES key wrapped with the
page's published RSA public key (leaf header) and an AES-ECB sign of
"keyword,token[,dice]"; encrypted responses use the same key.
Only the free daily roll is spent; earn-chance tasks are not faked.
"""
import base64
import json
import secrets
import time

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.asymmetric import padding as asym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.serialization import load_der_public_key

from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import BJ_ORIGIN, BeijingSession
from workspace.http_transport import RequestException

ENTRY = ('https://h5.bj.10086.cn/cmcc_activity/2026/act18/index.html'
         '?channelId=P00000140400&yx=9000365186')
KEYWORD = 'ActFlowDice2611'
CHANNEL = 'P00000140400_9000365186'
PUBLIC_KEY = ('MFwwDQYJKoZIhvcNAQEBBQADSwAwSAJBAKogSB6OTVba4Ux3FB4pEH0nfGVoIbb2'
              'hmufjy6UjZi1Q2Uay/qJ41XUBqUs6JHc6d0tBL6Jo19aWOmJnYdJzakCAwEAAQ==')

SPEC = {
    'id': 'bj-lucky-dice', 'title': '北京幸运摇色子', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '摇色子'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '北京移动', 'provinces': ('911',)},
    'note': '仅限北京移动号码；每日免费机会自动摇一次，赚机会任务不代做。',
    'extra_settings': {}, 'own_scopes': (),
}


def _aes_ecb(key, data, *, encrypt=True):
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    ctx = cipher.encryptor() if encrypt else cipher.decryptor()
    return ctx.update(data) + ctx.finalize()


def signed_headers(token, operation):
    aes_key = secrets.token_hex(8).encode('ascii')
    text = KEYWORD + ',' + token + (',dice' if operation == 'customPrize' else '')
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(text.encode()) + padder.finalize()
    public = load_der_public_key(base64.b64decode(PUBLIC_KEY))
    leaf = public.encrypt(aes_key, asym_padding.PKCS1v15())
    return aes_key, {
        'leaf': base64.b64encode(leaf).decode(),
        'sign': base64.b64encode(_aes_ecb(aes_key, padded)).decode(),
    }


class BjLuckyDiceClient:
    def __init__(self, context):
        self.context = context
        self.session = BeijingSession(context, entry=ENTRY)

    def connect(self):
        return self.session.connect()

    def _call(self, operation, *, write=False, before_submit=None):
        if write and before_submit is not None:
            before_submit()
        params = {'token': self.session.token,
                  'transactionid': int(time.time() * 1000), 'isApp': 1}
        headers = {}
        aes_key = None
        if operation in ('getActivityMain', 'customPrize'):
            aes_key, headers = signed_headers(self.session.token, operation)
            if operation == 'customPrize':
                params['type'] = 'dice'
        path = f'/{KEYWORD}/{operation}/{CHANNEL}/{KEYWORD}'
        try:
            response = self.session.session.get(
                BJ_ORIGIN + path, params=params, headers=headers,
                timeout=(10, 25), allow_redirects=False)
            value = response.json()
            encrypted = (value.get('data') or {}).get('encrypted') \
                if isinstance(value, dict) else None
            if encrypted:
                plain = _aes_ecb(aes_key, base64.b64decode(encrypted),
                                 encrypt=False)
                unpadder = sym_padding.PKCS7(128).unpadder()
                value = json.loads(
                    unpadder.update(plain) + unpadder.finalize())
        except (RequestException, ValueError) as error:
            raise ActivityError('请求中断，结果待核实；本次没有自动重发。' if write
                                else '连接北京活动服务失败，请稍后重试。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        if response.status_code != 200 or not isinstance(value, dict) \
                or str(value.get('result')) != '0':
            result = str(value.get('result', '')) if isinstance(value, dict) else ''
            hint = {'-99999': '会话已失效', '-103': '活动已结束'}.get(result, '')
            raise ActivityError(f'幸运摇色子未成功（result={result}）{hint}',
                                result or 'UPSTREAM_REJECTED', 409,
                                uncertain=write)
        return value

    def observe(self):
        value = self._call('getActivityMain')
        if str(value.get('isBj')) != '1':
            return {'done': True, 'eligible': False,
                    'summary': '当前省份未开放幸运摇色子',
                    'fields': {}, 'remaining': 0, 'prizes': []}
        remain = int(value.get('remainNum') or 0)
        return {'done': remain == 0, 'eligible': True,
                'summary': f'免费机会{remain}次',
                'fields': {'免费机会': remain}, 'remaining': remain,
                'prizes': []}

    def perform(self, kind, payload, before_submit):
        state = self.observe()
        if not state['remaining']:
            return {'done': True, 'message': '今日免费机会已用完。',
                    'prizes': [], 'observation': state}
        value = self._call('customPrize', write=True,
                           before_submit=before_submit)
        prizes = []
        for row in value.get('prizelist') or []:
            if isinstance(row, dict) and str(row.get('prizeType')) != '5':
                name = str(row.get('prizeDesc') or row.get('prizeName') or '')
                if name:
                    prizes.append({'name': name, 'status': '已中奖'})
        observation = self.observe()
        return {'done': observation['done'],
                'message': '摇色子抽中' + prizes[0]['name'] if prizes
                           else '摇色子未中奖',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return BjLuckyDiceClient(context)
