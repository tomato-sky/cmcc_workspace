"""福建流量银行 (bass-commonActServer/flowBank): tasks for flow points."""
import time

from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import FJ_ORIGIN, FujianBassSession

BASE = '/bass-commonActServer/flowBank'
SPEC = {
    'id': 'fj-flow-bank', 'title': '福建流量银行', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '做任务攒流量'},
    'default_enabled': True, 'start_time': '08:15', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '福建移动', 'provinces': ('591',)},
    'note': '仅限福建移动号码；自动完成流量银行任务，兑换在官方页面进行。',
    'extra_settings': {}, 'own_scopes': (),
}


class FjFlowBankClient:
    def __init__(self, context):
        self.context = context
        self.session = FujianBassSession(context, app_id=0,
                                         referer=FJ_ORIGIN + '/')

    def connect(self):
        return self.session.connect()

    def _tasks(self):
        data = self.session.get(BASE + '/taskInfo') or []
        if isinstance(data, dict):
            data = data.get('list') or data.get('tasks') or []
        return [t for t in data if isinstance(t, dict)]

    def observe(self):
        index = self.session.get(BASE + '/index') or {}
        tasks = self._tasks()
        todo = [t for t in tasks if str(t.get('completeStatus')) != '1']
        return {'done': not todo, 'eligible': True,
                'summary': f'待做任务{len(todo)}个',
                'fields': {'可兑流量': f"{index.get('exchangeFlow', '—')}"
                                       f"{index.get('exchangeFlowUnit', '')}",
                           '任务总数': len(tasks), '待做任务': len(todo)},
                'remaining': len(todo), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        done = 0
        for task in self._tasks():
            if str(task.get('completeStatus')) == '1':
                continue
            # Each task needs two reports: 0 -> 2 (doing) -> 1 (done).
            for _ in range(2):
                try:
                    self.session.post(BASE + '/doTask',
                                      {'taskId': task.get('id')},
                                      write=True, before_submit=before_submit,
                                      accept_codes=('1006',))
                except ActivityError as error:
                    if error.uncertain:
                        raise
                    break
                time.sleep(2)
            done += 1
        observation = self.observe()
        return {'done': observation['done'],
                'message': f'已上报{done}个流量银行任务，以官方回查为准。',
                'prizes': [], 'observation': observation}


def make_client(context):
    return FjFlowBankClient(context)
