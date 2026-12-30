"""北京周末转转乐 (qwhdhub turntable 1026091458, weekend draw)."""
from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession

ENTRY = ('https://wx.10086.cn/qwhdhub/turntable/1026091458'
         '?A_C_CODE=FmTgUbbTHJ&channelId=P00000140399&yx=9000352575')
SCOPE = 'qwhdhub:turntable:1026091458'

SPEC = {
    'id': 'bj-weekend-wheel', 'title': '北京周末转转乐', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '抽奖'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'weekdays': (5, 6),
    'start_at': None, 'end_at': None,
    'region': {'label': '北京移动', 'provinces': ('911',)},
    'note': '仅限北京移动号码；周六、周日每日免费抽一次，附加任务不代做。',
    'extra_settings': {}, 'own_scopes': (SCOPE,),
}


class BjWeekendWheelClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY, scope=SCOPE)

    def connect(self):
        return self.session.connect()

    def _remain(self):
        data = self.session.call('/lottery/remain', method='POST')
        if isinstance(data, dict):
            data = data.get('remain', data.get('count', 0))
        try:
            return max(0, int(data or 0))
        except (TypeError, ValueError):
            return 0

    def observe(self):
        remain = self._remain()
        return {'done': remain == 0, 'eligible': True,
                'summary': f'抽奖机会{remain}次',
                'fields': {'抽奖机会': remain}, 'remaining': remain,
                'prizes': []}

    def perform(self, kind, payload, before_submit):
        remain = self._remain()
        if not remain:
            return {'done': True, 'message': '今日抽奖机会已用完。',
                    'prizes': [], 'observation': self.observe()}
        try:
            data = self.session.call('/lottery/lotterySafely', write=True,
                                     before_submit=before_submit)
        except ActivityError as error:
            if error.code in ('NOT_WON', 'FAILED', 'NO_OPPORTUNITY') \
                    or '未中' in str(error):
                return {'done': True, 'message': '抽奖未中奖',
                        'prizes': [], 'observation': self.observe()}
            raise
        name = ''
        if isinstance(data, dict):
            name = str(data.get('prizeName') or data.get('name') or '')
        prizes = [{'name': name, 'status': '已中奖'}] if name else []
        return {'done': True,
                'message': '抽中' + name if name else '抽奖未中奖',
                'prizes': prizes, 'observation': self.observe()}


def make_client(context):
    return BjWeekendWheelClient(context)
