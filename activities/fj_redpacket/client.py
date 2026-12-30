"""福建手气红包 (luck red-packet share / mini-program open).

Own pending packets are listed through the APP-channel BASS token.
Opening a friend's packet only works with a WeChat mini-program
channel token (APP token is rejected with BASS-0001), configured
once on this page and kept in encrypted client state.
"""
from contextlib import contextmanager
from datetime import datetime
import time

from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import FJ_ORIGIN, FujianBassSession
from recharge.cmcc import SHANGHAI
from workspace.http_transport import RequestException, requests

SPEC = {
    'id': 'fj-redpacket', 'title': '福建手气红包', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '查待分享红包', 'open': '拆好友红包',
                'configure': '配置凭据'},
    'default_enabled': True, 'start_time': '08:20', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '福建移动', 'provinces': ('591',)},
    'channel_credential': {
        'label': '福建小程序Token',
        'hint': '请粘贴福建移动微信小程序渠道Token（Bearer后的一段）'},
    'prompt_payload': {'kind': 'open', 'key': 'encode_id',
                       'label': '请粘贴好友手气红包的分享码 encodeJoinId'},
    'note': '仅限福建移动号码；拆包需微信小程序渠道Token，APP凭据无法拆包；'
            '自拆与重复拆会被官方拒绝。',
    'extra_settings': {}, 'own_scopes': (),
}


class FjRedpacketClient:
    def __init__(self, context):
        self.context = context
        self.session = FujianBassSession(context, app_id='26',
                                         referer=FJ_ORIGIN + '/')

    @contextmanager
    def connect(self):
        with self.session.connect():
            yield self

    def _records(self):
        now = datetime.now(SHANGHAI)
        data = self.session.post(
            '/bass-preferentialAreaServer/luck/getUserLuckRecord',
            {'pageNum': 1, 'pageSize': 50, 'queryMonth': now.month,
             'queryYear': now.year}) or {}
        rows = data.get('list') if isinstance(data, dict) else data
        packets = []
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            name = str((row.get('prizeDto') or {}).get('prizeName') or '')
            if '手气红包' in name:
                packets.append(row)
        return packets

    def observe(self):
        packets = self._records()
        configured = bool(self.context.state_get('channel_credential', ''))
        return {'done': not packets, 'eligible': True,
                'summary': f'待分享手气红包{len(packets)}个',
                'fields': {'待分享红包': len(packets),
                           '小程序凭据': '已配置' if configured else '未配置'},
                'remaining': len(packets), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        if kind == 'configure':
            value = str((payload or {}).get('credential') or '').strip()
            value = value.removeprefix('Bearer ').strip()
            if not value or len(value) > 4096:
                raise ActivityError('请粘贴有效的小程序Token。',
                                    'INVALID_CREDENTIAL', 400)
            self.context.state_set('channel_credential', value)
            return {'done': False, 'message': '小程序Token已保存到本机加密存储。',
                    'prizes': [], 'observation': self.observe()}
        if kind == 'open':
            return self._open(str((payload or {}).get('encode_id') or ''),
                              before_submit)
        observation = self.observe()
        return {'done': observation['done'],
                'message': observation['summary']
                           + '；分享给好友当日拆包，双方得同等面值。',
                'prizes': [], 'observation': observation}

    def _open(self, encode_id, before_submit):
        token = str(self.context.state_get('channel_credential', '') or '')
        if not token:
            raise ActivityError('请先配置福建小程序Token。',
                                'CREDENTIAL_REQUIRED', 409)
        if not encode_id.strip():
            raise ActivityError('请粘贴好友红包分享码。', 'INVALID_OPERATION', 400)
        before_submit()
        try:
            with requests.Session(impersonate='chrome') as session:
                response = session.post(
                    FJ_ORIGIN + '/weixin/wxAppletService/bass/callService',
                    params={'math': int(time.time() * 1000)},
                    json={'serviceId': 30,
                          'params': {'encodeId': encode_id.strip(),
                                     'appId': 8,
                                     'timestamp': int(time.time() * 1000)}},
                    headers={'Authorization': 'Bearer ' + token,
                             'User-Agent': 'Mozilla/5.0 (Linux; Android 13) '
                                           'MicroMessenger/8.0.40',
                             'Referer': 'https://servicewechat.com/'},
                    timeout=(10, 25), allow_redirects=False)
                value = response.json()
        except (RequestException, ValueError) as error:
            raise ActivityError('拆包请求中断，结果待核实；本次没有自动重发。',
                                'RESULT_UNCERTAIN', uncertain=True) from error
        code = str(value.get('resp_code', value.get('code', ''))) \
            if isinstance(value, dict) else ''
        if code not in ('0', '0000', '200', ''):
            hint = {'1500': '不能拆自己的红包', '1510': '本月已拆过',
                    '1410': '红包已被拆', '1600': '次数已用完'}.get(code, '')
            raise ActivityError(f'拆包未成功（{code}）{hint}',
                                code or 'UPSTREAM_REJECTED', 409)
        data = value.get('data') if isinstance(value, dict) else {}
        name = str((data or {}).get('prizeName') or '手气红包')
        return {'done': True, 'message': '拆包成功：' + name,
                'prizes': [{'name': name, 'status': '已到账'}],
                'observation': self.observe()}


def make_client(context):
    return FjRedpacketClient(context)
