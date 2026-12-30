"""福建一起消消乐 (bass-commonAreaServer/H5Api/eliminate).

Level/score are AES-CBC/ZeroPadding with the page's published key,
prefixed by 9 random letters. Play is slow-paced and stops on the
-100 frequency limit; the server decides prizes, not the star count.
"""
import base64
import secrets
import string
import time

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import FJ_ORIGIN, FujianBassSession

BASE = '/bass-commonAreaServer/H5Api/eliminate'
AES_KEY = b'8cc70bf2a955c6bf'
AES_IV = b'1692bc56e8b783f4'

SPEC = {
    'id': 'fj-xiaoxiaole', 'title': '福建一起消消乐', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '闯关抽奖'},
    'default_enabled': True, 'start_time': '08:20', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '福建移动', 'provinces': ('591',)},
    'note': '仅限福建移动号码；每日闯关次数有限，慢速执行，频控自动停手。',
    'extra_settings': {'max_plays': ('int', 5, '每日最多局数')},
    'own_scopes': (),
}


def aes_encode(value):
    data = str(value).encode()
    data += b'\x00' * (-len(data) % 16)
    cipher = Cipher(algorithms.AES(AES_KEY), modes.CBC(AES_IV))
    ctx = cipher.encryptor()
    encrypted = ctx.update(data) + ctx.finalize()
    prefix = ''.join(secrets.choice(string.ascii_letters) for _ in range(9))
    return prefix + base64.b64encode(encrypted).decode()


class FjXiaoxiaoleClient:
    def __init__(self, context):
        self.context = context
        self.session = FujianBassSession(
            context, app_id='0', referer=FJ_ORIGIN + '/bass-eliminateHappyH5/')

    def connect(self):
        return self.session.connect()

    def observe(self):
        index = self.session.get(BASE + '/indexInfo',
                                 accept_codes=('-100',)) or {}
        return {'done': False, 'eligible': True,
                'summary': f"当前关卡{index.get('gameLevel', '—')}",
                'fields': {'当前关卡': index.get('gameLevel', '—'),
                           '体力': index.get('physicalPower', '—'),
                           '金币': index.get('gold', '—')},
                'remaining': None, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        limit = int(self.context.settings.get('max_plays', 5) or 5)
        played = 0
        for _ in range(min(limit, 10)):
            index = self.session.get(BASE + '/indexInfo',
                                     accept_codes=('-100',)) or {}
            level = index.get('gameLevel')
            if level is None:
                messages.append('关卡读取受限，已停手')
                break
            token_data = self.session.post(
                BASE + '/getDailyPlayLimit', {}, write=True,
                before_submit=before_submit, accept_codes=('-100',)) or {}
            if token_data.get('reachedLimit') or not token_data.get('playToken'):
                messages.append('今日闯关次数已用完')
                break
            try:
                data = self.session.post(BASE + '/playEnd', {
                    'gameLevel': aes_encode(level),
                    'score': aes_encode(3),
                    'isOld': False,
                    'playToken': token_data['playToken'],
                }, write=True, before_submit=before_submit,
                    accept_codes=('-100',))
            except ActivityError as error:
                if error.uncertain:
                    raise
                messages.append('本局未通过官方确认，已停手')
                break
            played += 1
            name = str((data or {}).get('prizeName') or '')
            if name and '谢谢' not in name:
                prizes.append({'name': name, 'status': '已中奖'})
                messages.append('抽中' + name)
            time.sleep(12)
        if played:
            messages.insert(0, f'闯关{played}局')
        observation = self.observe()
        return {'done': True,
                'message': '；'.join(messages) or '今日无可闯关次数。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return FjXiaoxiaoleClient(context)
