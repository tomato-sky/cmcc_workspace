"""山海漳州翻牌抽奖 (qwhdhub flipcard 1026091528, ends 2026-12-31)."""
from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession

ENTRY = 'https://wx.10086.cn/qwhdhub/flipcard/1026091528?A_C_CODE=SJU8qQs1Lm'
SCOPE = 'qwhdhub:flipcard:1026091528'
SPEC = {
    'id': 'fj-zhangzhou-flip', 'title': '漳州翻卡抽奖', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '翻牌抽奖'},
    'default_enabled': True, 'start_time': '08:15', 'repeatable': True,
    'start_at': None, 'end_at': '2027-01-01T00:00:00+08:00',
    'region': {'label': '漳州移动', 'provinces': ('591',),
               'cities': ('596', '0596')},
    'note': '仅限漳州移动号码，活动至2026-12-31；中奖券需在我的卡券手动使用。',
    'extra_settings': {}, 'own_scopes': (SCOPE,),
}


class FjZhangzhouFlipClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY, scope=SCOPE)

    def connect(self):
        return self.session.connect()

    def _chance(self):
        try:
            data = self.session.call('/redeem/getUserChance')
        except ActivityError as error:
            return str(error.code)
        if isinstance(data, dict):
            return str(data.get('code') or data.get('status') or '')
        return str(data or '')

    def observe(self):
        chance = self._chance()
        return {'done': chance == 'CANNOT_PLAY', 'eligible': True,
                'summary': {'CAN_PLAY': '可翻牌', 'CAN_DO_TASK': '需先做任务',
                            'CANNOT_PLAY': '今日机会已用完'}.get(
                                chance, '机会状态：' + chance),
                'fields': {'机会状态': chance}, 'remaining': None,
                'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        for _ in range(10):
            if self._chance() != 'CAN_PLAY':
                break
            try:
                data = self.session.call('/lottery/lotterySafely', write=True,
                                         before_submit=before_submit)
            except ActivityError as error:
                if '未中' in str(error) or error.code == 'NOT_WON':
                    messages.append('翻牌未中奖')
                    break
                raise
            name = ''
            if isinstance(data, dict):
                name = str(data.get('prizeName') or '')
            if name:
                prizes.append({'name': name,
                               'status': '已中奖（我的卡券手动使用）'})
                messages.append('翻牌抽中' + name)
            else:
                messages.append('翻牌未中奖')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日无翻牌机会。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return FjZhangzhouFlipClient(context)
