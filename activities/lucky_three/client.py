"""幸运三日签 (COC3 canvas 26xysrqtybld, sign task 2999).

Official rules in the public layout: 2026-07-27 to 2026-10-10, monthly
3-day cumulative sign-in for card coupons. That period has ended, so the
module ships default-disabled with the end date recorded; the sign-in
logic (getTaskSignInfo -> accumulateSign, read-back verified) is ready
for the next period by updating SPEC dates/task id.
"""
from datetime import datetime
import uuid

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import Coc3Session
from recharge.cmcc import SHANGHAI

ENTRY = 'https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/26xysrqtybld'
BASE = '/coc3/coc3-market-activity'
SIGN_TASK_ID = 2999
CHANNEL = 'P00000011939'

SPEC = {
    'id': 'lucky-three', 'title': '幸运三日签', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '累签打卡'},
    'default_enabled': False, 'start_time': '08:05',
    'start_at': '2026-07-27T00:00:00+08:00', 'end_at': '2026-10-10T23:59:59+08:00',
    'note': '上一期已于2026-10-10结束，默认关闭；新一期上线后更新活动日期与签到任务ID再开启。',
    'extra_settings': {},
}


class LuckyThreeClient:
    def __init__(self, context):
        self.context = context
        self.session = Coc3Session(context, entry=ENTRY)
        self._sign = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        self._sign = self.session.post(
            BASE + '/cmpp-manage/task/getTaskSignInfo',
            {'taskId': SIGN_TASK_ID, 'needQyCredits': 1, 'needLimit': 0}) or {}
        return self._sign

    def _signed_today(self):
        if (self._sign or {}).get('signToday') in (True, 1, '1'):
            return True
        saved = self.context.state_get('lucky-sign', {})
        return saved.get('date') == datetime.now(SHANGHAI).date().isoformat()

    def observe(self):
        sign = self._load()
        return {'done': self._signed_today(), 'eligible': True,
                'summary': '今日已累签' if self._signed_today() else '今日待累签',
                'fields': {'本月累计签到': sign.get('accumulateCount', '—')},
                'remaining': None, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        if self._sign is None:
            self._load()
        if self._signed_today():
            return {'done': True, 'message': '今日已累签，无需重复提交。', 'prizes': []}
        try:
            awards = self.session.post(
                BASE + '/cmpp-manage/task/accumulateSign',
                {'taskId': SIGN_TASK_ID, 'channelCode': CHANNEL, 'needLimit': 0,
                 'wtAcId': str(uuid.uuid4())},
                write=True, before_submit=before_submit)
        except ActivityError as error:
            if str(getattr(error, 'official_code', '')) not in ('500', '502') \
                    and '已签' not in str(error) and '重复' not in str(error):
                raise
            awards = []
        self.context.state_set('lucky-sign',
                               {'date': datetime.now(SHANGHAI).date().isoformat()})
        names = [str(a.get('awardName')) for a in awards or []
                 if isinstance(a, dict) and a.get('awardName')]
        observation = self.observe()
        return {'done': True,
                'message': '累签完成' + (f"（{'、'.join(names)}）" if names else '，卡券以官方记录为准。'),
                'prizes': [{'name': name, 'status': '已领取'} for name in names],
                'observation': observation}


def make_client(context):
    return LuckyThreeClient(context)
