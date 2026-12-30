"""福建好礼大转盘 / 优惠抽奖 (bass-preferentialAreaServer/luck).

Same backend serves both names: finish App-visible tasks to earn
chances, then join the wheel until chances run out. Invite-help
tasks (type 3/4) are never self-reported.
"""
from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import FJ_ORIGIN, FujianBassSession

BASE = '/bass-preferentialAreaServer/luck'
SPEC = {
    'id': 'fj-luck-wheel', 'title': '福建好礼大转盘', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '做任务+抽奖', 'draw': '抽奖'},
    'default_enabled': True, 'start_time': '08:15', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '福建移动', 'provinces': ('591',)},
    'note': '仅限福建移动号码；优惠专区天天大转盘，邀请助力任务不代做，'
            '手气红包需好友拆包。',
    'extra_settings': {'auto_draw': ('bool', True, '自动抽奖')},
    'own_scopes': (),
}


class FjLuckWheelClient:
    def __init__(self, context):
        self.context = context
        self.session = FujianBassSession(context, app_id='26',
                                         referer=FJ_ORIGIN + '/')

    def connect(self):
        return self.session.connect()

    def _index(self):
        return self.session.get(BASE + '/index') or {}

    def observe(self):
        index = self._index()
        remain = int(index.get('surplusLuckCount') or 0)
        tasks = [t for t in index.get('taskList') or [] if isinstance(t, dict)]
        todo = [t for t in tasks if not t.get('complete')
                and int(t.get('taskType') or 0) not in (3, 4)]
        return {'done': remain == 0 and not todo, 'eligible': True,
                'summary': f'抽奖机会{remain}次，待做任务{len(todo)}个',
                'fields': {'抽奖机会': remain, '待做任务': len(todo),
                           '今日已抽': index.get('joinCount', '—')},
                'remaining': remain, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        if kind == 'action':
            done = 0
            for task in self._index().get('taskList') or []:
                if not isinstance(task, dict) or task.get('complete'):
                    continue
                task_type = int(task.get('taskType') or 0)
                if task_type in (3, 4):
                    continue
                url = str(task.get('taskUrl') or '')
                if url.startswith('https://'):
                    try:
                        self.session.session.get(
                            url.replace('{token}', ''), timeout=(10, 25))
                    except Exception:
                        pass
                try:
                    self.session.get(
                        f"{BASE}/doTask/{task_type}/{task.get('id')}",
                        write=True, before_submit=before_submit)
                    done += 1
                except ActivityError as error:
                    if error.uncertain:
                        raise
            if done:
                messages.append(f'完成任务{done}个')
        if kind == 'draw' or self.context.settings.get('auto_draw', True):
            for _ in range(10):
                if int(self._index().get('surplusLuckCount') or 0) <= 0:
                    break
                try:
                    data = self.session.get(BASE + '/join', write=True,
                                            before_submit=before_submit,
                                            accept_codes=('1600',))
                except ActivityError as error:
                    if error.uncertain:
                        raise
                    break
                name = str((data or {}).get('prizeName') or '')
                if name and '谢谢' not in name:
                    prizes.append({'name': name, 'status': '已中奖'})
                    messages.append('抽中' + name)
                else:
                    messages.append('抽奖未中奖')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日无可自动完成项。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return FjLuckWheelClient(context)
