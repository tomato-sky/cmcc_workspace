"""郑州移动微信公众号签到 (YD66).

Identity on this channel is the openId+userId pair from the WeChat
sign-in link, configured once on the activity page and kept in
encrypted client state; it is never echoed back.
"""
from urllib.parse import parse_qs, urlencode, urlsplit

from activities.activity_common.base import ActivityError
from activities.activity_common.channel import (ChannelCredentialClient,
                                                official_message)

SIGN_URL = 'https://zxkwx-boot.hacitd.com/wx-act/signAct/signActApi/signInNow/'

SPEC = {
    'id': 'zhengzhou-sign', 'title': '郑州移动微信签到', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '签到', 'configure': '配置凭据'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '郑州移动', 'provinces': ('371',),
               'cities': ('371', '0371')},
    'channel_credential': {'label': '郑州微信签到参数',
                           'hint': '请粘贴郑州移动微信签到链接，或openId=...&userId=...参数串'},
    'note': '仅限郑州移动号码；需配置微信渠道签到参数后自动签到，'
            '参数等同登录凭据，只存本机加密存储、不回显。',
    'extra_settings': {},
    'own_scopes': (),
}


class ZhengzhouSignClient(ChannelCredentialClient):
    credential_label = '郑州微信签到参数'

    def normalize_credential(self, value):
        value = super().normalize_credential(value)
        query = urlsplit(value).query if '://' in value else value.lstrip('?')
        params = parse_qs(query)
        open_id = (params.get('openId') or [''])[0]
        user_id = (params.get('userId') or [''])[0]
        if not open_id or not user_id:
            raise ActivityError('未找到 openId 与 userId，请粘贴完整签到链接或参数串。',
                                'INVALID_CREDENTIAL', 400)
        return urlencode({'openId': open_id, 'userId': user_id})

    def _submit(self, credential, before_submit):
        value = self.request_json(
            'GET', SIGN_URL + '?' + credential, write=True,
            before_submit=before_submit,
            headers={'User-Agent': 'Mozilla/5.0 (Linux; Android 13) '
                                   'MicroMessenger/8.0.40'})
        message = official_message(value)
        return {'done': True,
                'message': '郑州移动微信签到已提交' + (f'：{message}' if message else '，结果以官方记录为准。'),
                'prizes': []}


def make_client(context):
    return ZhengzhouSignClient(context)
