"""北京移动签到赢好礼 (h5.bj.10086.cn ActSignIn2023 + flip)."""
from activities.activity_common.provincial import BeijingSession

ENTRY = ('https://h5.bj.10086.cn/cmcc_app/checkin/index.html'
         '?channelId=P00000132551&yx=1391563108')
REGION = {'label': '北京移动', 'provinces': ('911',)}

SPEC = {
    'id': 'bj-checkin', 'title': '北京签到赢好礼', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '签到+翻牌', 'sign': '签到'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None, 'region': REGION,
    'note': '仅限北京移动号码；每日签到后自动翻牌，奖品以官方记录为准。',
    'extra_settings': {'auto_flip': ('bool', True, '自动翻牌')},
    'own_scopes': (),
}


def _prizes(value):
    rows = value.get('prizelist') if isinstance(value, dict) else None
    prizes = []
    for row in rows or []:
        if isinstance(row, dict):
            name = str(row.get('prizeDesc') or row.get('prizeName') or '')
            if name:
                prizes.append({'name': name, 'status': '已中奖'})
    return prizes


class BjCheckinClient:
    def __init__(self, context):
        self.context = context
        self.session = BeijingSession(context, entry=ENTRY)

    def connect(self):
        return self.session.connect()

    def _status(self):
        return self.session.call('/ActSignIn2023/getSignIn/JT/ActSignIn2023JT')

    def _flip_count(self):
        value = self.session.call('/ActSignintoflip/queryStatus/JT/ActSignintoflipJT')
        try:
            return max(0, int(value.get('count') or 0))
        except (TypeError, ValueError):
            return 0

    def observe(self):
        value = self._status()
        signed = value.get('isSignIn') in (True, 1, '1', 'true')
        days = len(value.get('signInList') or [])
        flips = self._flip_count() if signed else 0
        return {'done': signed and flips == 0, 'eligible': True,
                'summary': '今日已签到' if signed else '今日未签到',
                'fields': {'本月累计签到': f'{days}天', '今日签到': '已签' if signed else '未签',
                           '翻牌机会': flips},
                'remaining': flips, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        value = self._status()
        if value.get('isSignIn') not in (True, 1, '1', 'true'):
            result = self.session.call(
                '/ActSignIn2023/doPrize/JT/ActSignIn2023JT', {'type': 'sign'},
                write=True, before_submit=before_submit)
            prizes.extend(_prizes(result))
            messages.append('签到完成')
        else:
            messages.append('今日已签到')
        if kind == 'action' and self.context.settings.get('auto_flip', True):
            for _ in range(min(self._flip_count(), 10)):
                result = self.session.call(
                    '/ActSignintoflip/doPrize/JT/ActSignintoflipJT',
                    write=True, before_submit=before_submit)
                won = _prizes(result)
                prizes.extend(won)
                messages.append('翻牌抽中' + won[0]['name'] if won else '翻牌未中奖')
                if self._flip_count() == 0:
                    break
        observation = self.observe()
        return {'done': observation['done'], 'message': '；'.join(messages),
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return BjCheckinClient(context)
