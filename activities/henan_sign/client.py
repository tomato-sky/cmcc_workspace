"""河南移动 H5 签到 (h5.ha.chinamobile.com).

The sign-in lives on the Henan H5 channel behind its own SSO cookie,
which the shared APP login cannot mint, so the cookie is configured
once on the activity page and kept in encrypted client state.
"""
import re

from activities.activity_common.base import ActivityError
from activities.activity_common.channel import (ChannelCredentialClient,
                                                official_message)

SIGN_URL = ('https://h5.ha.chinamobile.com/hnmccClientWap/'
            'signNewEdition/signDraw4h.do')

SPEC = {
    'id': 'henan-sign', 'title': '河南移动签到', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '签到', 'configure': '配置凭据'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '河南移动', 'provinces': ('371',)},
    'channel_credential': {'label': '河南移动H5 Cookie',
                           'hint': '请粘贴河南移动签到页Cookie（hncmjsSSOCookie=...一段即可）'},
    'note': '仅限河南移动号码；需配置河南移动H5渠道Cookie后自动签到，'
            '凭据只存本机加密存储、不回显。',
    'extra_settings': {},
    'own_scopes': (),
}


class HenanSignClient(ChannelCredentialClient):
    credential_label = '河南移动H5 Cookie'

    def normalize_credential(self, value):
        value = super().normalize_credential(value)
        match = re.search(r'hncmjsSSOCookie=([^;\s]+)', value)
        if match:
            return 'hncmjsSSOCookie=' + match[1]
        if '=' not in value:
            return 'hncmjsSSOCookie=' + value
        raise ActivityError('未找到 hncmjsSSOCookie，请粘贴该段Cookie。',
                            'INVALID_CREDENTIAL', 400)

    def _submit(self, credential, before_submit):
        value = self.request_json(
            'POST', SIGN_URL, write=True, before_submit=before_submit,
            data={'channel': 'channel_WDTB', 'taskId': '', 'from': '',
                  'group': 'false'},
            headers={'Cookie': credential,
                     'Content-Type': 'application/x-www-form-urlencoded',
                     'Referer': 'https://h5.ha.chinamobile.com/'})
        message = official_message(value)
        if isinstance(value, dict) and str(value.get('code', '')) in (
                '401', '403', '-1') and '登录' in message:
            raise ActivityError('河南移动Cookie已失效，请在本页重新配置。',
                                'CREDENTIAL_EXPIRED', 401)
        return {'done': True,
                'message': '河南移动签到已提交' + (f'：{message}' if message else '，结果以官方记录为准。'),
                'prizes': []}


def make_client(context):
    return HenanSignClient(context)
