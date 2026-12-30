"""AI豆苗养成记 protocol client (COC3 rights market).

Public layout confirms activity 17692 / sign task 3115 / task list 55,
running to 2027-01-20. Sign-in, free browse/share tasks and sunshine
bubble claims only; order/invite/follow tasks are never performed and
sunshine exchange stays in the official page (Monday window).
"""
from datetime import datetime
import re
import uuid

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import Coc3Session
from recharge.cmcc import SHANGHAI

ENTRY = ('https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/2026dmycj'
         '?pageRecorded=true&channelCode=P00000011939')
BASE = '/coc3/coc3-market-activity'
ACTIVITY_ID = 17692
SIGN_TASK_ID = 3115
TASK_LIST_ID = 55
CHANNEL = 'P00000011939'

SPEC = {
    'id': 'ai-seed', 'title': 'AI豆苗养成记', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '签到+任务+领阳光值'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': '2026-09-09T00:00:00+08:00', 'end_at': '2027-01-20T23:59:59+08:00',
    'note': '阳光值须主动领取（生成7天内有效），2027-01-20过期清零；兑换在官方页周一限时时段。',
    'extra_settings': {},
}


class AiSeedClient:
    def __init__(self, context):
        self.context = context
        self.session = Coc3Session(context, entry=ENTRY)
        self._state = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        home = self.session.post(BASE + '/api/activity/slgCredits/getSlgCreditsHomePage',
                                 {'activityId': ACTIVITY_ID}) or {}
        growth = self.session.post(BASE + '/api/activity/slgCredits/queryGrowthValue',
                                   {'activityId': ACTIVITY_ID}) or {}
        sign = self.session.post(BASE + '/cmpp-manage/task/getTaskSignInfo',
                                 {'taskId': SIGN_TASK_ID, 'needQyCredits': 1, 'needLimit': 0}) or {}
        tasks = self.session.post(BASE + '/cmpp-manage/task/getGrowthTaskList',
                                  {'taskListId': TASK_LIST_ID}) or []
        self._state = {'home': home, 'growth': growth, 'sign': sign,
                       'tasks': tasks if isinstance(tasks, list) else []}
        return self._state

    def _signed_today(self, state):
        if state['sign'].get('signToday') in (True, 1, '1'):
            return True
        saved = self.context.state_get('seed-sign', {})
        return saved.get('date') == datetime.now(SHANGHAI).date().isoformat()

    @staticmethod
    def _free_tasks(tasks):
        free = []
        for task in tasks:
            if not isinstance(task, dict) or str(task.get('isFinish')) == '1':
                continue
            if str(task.get('taskType')) not in ('1', '2'):
                continue
            title = str(task.get('taskMainTitle') or '')
            if any(word in title for word in ('邀请', '订购', '关注', '开通', '购买')):
                continue
            free.append(task)
        return free

    def observe(self):
        state = self._load()
        status = state['home'].get('status')
        bubbles = state['home'].get('unreceivedCreditsVOList') or []
        free = self._free_tasks(state['tasks'])
        signed = self._signed_today(state)
        return {
            'done': signed and not free and not bubbles,
            'eligible': False if str(status) == '2' else True,
            'summary': ('官方确认无参与资格' if str(status) == '2' else
                        f"今日{'已签到' if signed else '待签到'}，待做免费任务{len(free)}个，"
                        f"待领阳光值气泡{len(bubbles)}个"),
            'fields': {'阳光值余额': state['growth'].get('growthValue', '—'),
                       '累计签到天数': state['sign'].get('accumulateCount', '—'),
                       '待领气泡': len(bubbles),
                       '任务进度': f"{sum(1 for t in state['tasks'] if str(t.get('isFinish')) == '1')}"
                                   f"/{len(state['tasks'])}"},
            'remaining': len(bubbles),
            'prizes': [{'name': f"{b.get('showName', '阳光值')} {b.get('showNum', '')}".strip(),
                        'status': '待领取'} for b in bubbles if isinstance(b, dict)],
        }

    def perform(self, kind, payload, before_submit):
        state = self._state or self._load()
        if str(state['home'].get('status')) == '2':
            raise ActivityError('官方确认不符合AI豆苗参与资格。', 'INELIGIBLE', 409)
        messages, prizes = [], []
        if not self._signed_today(state):
            try:
                awards = self.session.post(
                    BASE + '/cmpp-manage/task/accumulateSign',
                    {'taskId': SIGN_TASK_ID, 'channelCode': CHANNEL, 'needLimit': 0,
                     'wtAc': 'P00000008211_', 'wtAcId': str(uuid.uuid4())},
                    write=True, before_submit=before_submit)
                names = [str(a.get('awardName')) for a in awards or []
                         if isinstance(a, dict) and a.get('awardName')]
                messages.append('签到浇水完成' + (f"（{'、'.join(names)}）" if names else ''))
            except ActivityError as error:
                if str(getattr(error, 'official_code', '')) not in ('500', '502') \
                        and '已签' not in str(error) and '重复' not in str(error):
                    raise
                messages.append('官方确认今日已签到')
            self.context.state_set('seed-sign',
                                   {'date': datetime.now(SHANGHAI).date().isoformat()})
        for task in self._free_tasks(state['tasks']):
            title = str(task.get('taskMainTitle') or '任务')
            if str(task.get('taskType')) == '2':
                self.session.post(BASE + '/cmpp-manage/task/share',
                                  {'channelCode': CHANNEL, 'visitUrl': '2026dmycj',
                                   'taskId': task['taskId']},
                                  write=True, before_submit=before_submit)
            else:
                match = re.search(r'/online/([A-Za-z0-9_-]+)',
                                  str(task.get('unfinishRedirectUrl') or ''))
                if not match:
                    continue
                self.session.post(BASE + '/cmpp-manage/task/visit',
                                  {'channelCode': CHANNEL, 'visitUrl': match.group(1),
                                   'taskId': task['taskId']},
                                  write=True, before_submit=before_submit)
            messages.append(f'已完成任务：{title}')
        state = self._load()
        for bubble in state['home'].get('unreceivedCreditsVOList') or []:
            if not isinstance(bubble, dict) or bubble.get('recordId') is None:
                continue
            self.session.post(BASE + '/api/activity/slgCredits/getGrowthBubble',
                              {'activityId': ACTIVITY_ID,
                               'creditsRecordId': bubble['recordId'],
                               'referer': '2026dmycj', 'channelNo': CHANNEL},
                              write=True, before_submit=before_submit)
            name = f"{bubble.get('showName', '阳光值')} {bubble.get('showNum', '')}".strip()
            prizes.append({'name': name, 'status': '已领取',
                           'amount': bubble.get('showNum'), 'unit': '阳光值'})
        if prizes:
            messages.append(f'已领取{len(prizes)}个阳光值气泡')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日已完成，无待领阳光值。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return AiSeedClient(context)
