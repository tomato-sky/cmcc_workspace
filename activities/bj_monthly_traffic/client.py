"""北京月月赢流量 (h5.bj.10086.cn task-system tree).

Daily core loop: water once, pick the sign fruit and ripe fruits,
report jump tasks (types 4/6/103), claim finished-task experience,
settle reward fruit and claim reached stage prizes. Invite, paid
order and WeCom tasks are never done.
"""
from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import BeijingSession

ENTRY = ('https://h5.bj.10086.cn/cmcc_vact/task-tree/index.html'
         '?yx=1216915001&channelId=P00000100909')
APP_INFO = {'ver': 840, 'version': 'bjservice_ios_8.4.0', 'os': 'ios'}
SKIP_TYPES = (4, 6, 103)
SKIP_WORDS = ('邀请', '订购', '付费', '充值', '缴费', '企业微信', '加好友')

SPEC = {
    'id': 'bj-monthly-traffic', 'title': '北京月月赢流量', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '浇水+任务+领奖'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '北京移动', 'provinces': ('911',)},
    'note': '仅限北京移动号码；浇水摘果、跳转任务与阶段奖自动完成，'
            '邀请/订购/企微任务不代做。',
    'extra_settings': {}, 'own_scopes': (),
}


class BjMonthlyTrafficClient:
    def __init__(self, context):
        self.context = context
        self.session = BeijingSession(context, entry=ENTRY)

    def connect(self):
        return self.session.connect()

    def _call(self, path, params=None, **kwargs):
        return self.session.call(path, method=kwargs.pop('method', 'GET'),
                                 params={'channel': 'JT', **(params or {})},
                                 **kwargs)

    def _tasks(self):
        value = self._call('/task-system/queryMyTaskListSt', APP_INFO)
        return value

    def _tree(self):
        return self._call('/task-system/lookFlowTreeSt')

    @staticmethod
    def _task_rows(value):
        rows = value.get('task_info') if isinstance(value, dict) else None
        return [r for r in rows or [] if isinstance(r, dict)]

    @staticmethod
    def _doable(task):
        title = str(task.get('title') or task.get('taskName') or '')
        return (str(task.get('status')) == '1'
                and int(task.get('taskType') or 0) in SKIP_TYPES
                and not task.get('businessIds')
                and not any(word in title for word in SKIP_WORDS))

    def observe(self):
        tasks = self._tasks()
        tree = self._tree()
        rows = self._task_rows(tasks)
        todo = [t for t in rows if self._doable(t)]
        claimable = [t for t in rows if str(t.get('status')) == '2']
        ripe = [f for f in tree.get('fruit_info') or []
                if isinstance(f, dict) and str(f.get('status')) == '1']
        done = not todo and not claimable and not ripe \
            and not int(tree.get('signFruit') or 0)
        return {'done': done, 'eligible': True,
                'summary': f"本月完成{tasks.get('curTaskNum', '—')}个任务，"
                           f'待做{len(todo)}个',
                'fields': {'小树等级': tree.get('level', '—'),
                           '可浇水次数': tree.get('wateringCount', '—'),
                           '成熟果': len(ripe), '待领任务奖励': len(claimable),
                           '本月完成任务': tasks.get('curTaskNum', '—')},
                'remaining': len(todo), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        tree = self._tree()
        if int(tree.get('wateringCount') or 0) > 0:
            try:
                self._call('/task-system/wateringSt', write=True,
                           before_submit=before_submit)
                messages.append('已浇水')
            except ActivityError as error:
                if error.uncertain:
                    raise
                messages.append('浇水未通过官方确认')
        if int(tree.get('signFruit') or 0) > 0:
            value = self.session.call(
                '/task-system/pickSign', {}, method='POST',
                params={'channel': 'JT'}, write=True,
                before_submit=before_submit, body_token=False)
            messages.append(f"领签到果{value.get('traffic_num', '')}")
        picked = self._pick_ripe(before_submit)
        if picked:
            messages.append(f'摘成熟果{picked}个')
        completed = 0
        for task in self._task_rows(self._tasks()):
            if not self._doable(task):
                continue
            try:
                self._call('/task-system/skipTaskToFinishSt',
                           {'task_id': task.get('id')}, write=True,
                           before_submit=before_submit)
                completed += 1
            except ActivityError as error:
                if error.uncertain:
                    raise
        if completed:
            messages.append(f'完成跳转任务{completed}个')
        claimed = 0
        for task in self._task_rows(self._tasks()):
            if str(task.get('status')) != '2':
                continue
            try:
                self._call('/task-system/getExperienceSt',
                           {'task_id': task.get('id')}, write=True,
                           before_submit=before_submit)
                claimed += 1
            except ActivityError as error:
                if error.uncertain:
                    raise
        if claimed:
            messages.append(f'领任务奖励{claimed}个')
        if completed or claimed:
            try:
                self._call('/task-system/getTaskFruitSt', APP_INFO, write=True,
                           before_submit=before_submit,
                           accept_results=('610',))
                picked = self._pick_ripe(before_submit)
                if picked:
                    messages.append(f'结算后再摘果{picked}个')
            except ActivityError as error:
                if error.uncertain:
                    raise
        tasks = self._tasks()
        current = int(tasks.get('curTaskNum') or 0)
        for award in sorted(tasks.get('awardInfo') or [],
                            key=lambda a: int(a.get('stageNum') or 0)
                            if isinstance(a, dict) else 0):
            if not isinstance(award, dict):
                continue
            if str(award.get('awardState')) == '1' \
                    and current >= int(award.get('stageNum') or 0):
                value = self._call(
                    '/task-system/customStageTaskPrize/JT/TaskSystem',
                    {'awardName': award.get('awardName', '')}, write=True,
                    before_submit=before_submit)
                for row in value.get('prizelist') or []:
                    if isinstance(row, dict):
                        name = str(row.get('prizeName')
                                   or row.get('prizeDesc') or '')
                        if name:
                            prizes.append({'name': name, 'status': '已领取'})
                messages.append('已领阶段奖')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日无可自动完成项。',
                'prizes': prizes, 'observation': observation}

    def _pick_ripe(self, before_submit):
        picked = 0
        for fruit in self._tree().get('fruit_info') or []:
            if not isinstance(fruit, dict) or str(fruit.get('status')) != '1':
                continue
            value = self._call('/task-system/pickFruitSt',
                               {'id': fruit.get('id'), 'type': fruit.get('type')},
                               write=True, before_submit=before_submit)
            picked += 1
            _ = value.get('traffic_num')
        return picked


def make_client(context):
    return BjMonthlyTrafficClient(context)
