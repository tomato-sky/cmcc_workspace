"""爱购日秒杀 (COC3 activity 17523).

Reads the official session list; submits once only while a session is
actually in progress. Auto participation ships off because seckill
prizes may carry a bean/price cost shown only in the official page.
"""
from activities.activity_common.base import ActivityError
from activities.activity_common.clients import Coc3Session

ENTRY = 'https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/yidongaini'
BASE = '/coc3/coc3-market-activity'
ACTIVITY_ID = 17523

SPEC = {
    'id': 'aigou-seckill', 'title': '爱购日秒杀', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '参与进行中场次'},
    'default_enabled': False, 'start_time': '09:55', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '自动参与默认关闭；开启后仅在场次进行中提交一次，结果不确定不重放。',
    'extra_settings': {},
}


class AigouSeckillClient:
    def __init__(self, context):
        self.context = context
        self.session = Coc3Session(context, entry=ENTRY)
        self._sessions = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        data = self.session.get(
            BASE + '/arrange/getProByActId',
            params={'activityId': ACTIVITY_ID, 'selfChannelCode': 'P0000011939',
                    'batchId': 0, 'showLimit': 1, 'seckillType': 1, 'from': 'page'}) or {}
        sessions = data.get('subActivityList') if isinstance(data, dict) else None
        self._sessions = sessions if isinstance(sessions, list) else []
        return self._sessions

    @staticmethod
    def _label(session):
        status = {'0': '未开始', '1': '进行中', '2': '已结束'}.get(
            str(session.get('activityStatus')), '未知')
        return f"{session.get('startTime', '')}~{session.get('endTime', '')} {status}"

    def observe(self):
        sessions = self._load()
        live = [s for s in sessions if str(s.get('activityStatus')) == '1']
        return {'done': bool(sessions) and not live and
                        all(str(s.get('activityStatus')) == '2' for s in sessions),
                'eligible': True,
                'summary': f'进行中场次{len(live)}个' if live else '当前无进行中场次',
                'fields': {'场次': '；'.join(self._label(s) for s in sessions[:6]) or '官方未下发场次'},
                'remaining': len(live), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        sessions = self._sessions or self._load()
        live = [s for s in sessions if str(s.get('activityStatus')) == '1']
        if not live:
            return {'done': False, 'message': '当前无进行中场次，未提交。', 'prizes': []}
        target = live[0]
        try:
            data = self.session.post(BASE + '/arrange/seckill',
                                     {'activityId': ACTIVITY_ID,
                                      'subActivityId': target['id']},
                                     write=True, before_submit=before_submit)
        except ActivityError as error:
            if any(word in str(error) for word in ('已参与', '重复', '上限', '售罄', '抢完')):
                return {'done': True, 'message': f'官方确认：{error}', 'prizes': []}
            raise
        name = ''
        if isinstance(data, dict):
            name = str(data.get('prizeName') or data.get('name') or '')
        return {'done': True,
                'message': f'已参与本场秒杀{f"：{name}" if name else "，结果以官方订单为准"}。',
                'prizes': [{'name': name, 'status': '已秒杀'}] if name else []}


def make_client(context):
    return AigouSeckillClient(context)
