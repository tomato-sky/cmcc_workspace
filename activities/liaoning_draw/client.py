"""辽宁移动「充值先领券」每日抽奖 (qwhdhub goldeneggs 1025093012).

Browse tasks grant the daily draw; the draw itself is
GET /lottery/lotterySafely and answers DO_TASK when another task must
be finished first. The server counts days in UTC, so the daily chance
refreshes at 08:00 Beijing time. Invite tasks are never finished.
"""
from datetime import datetime

from recharge.cmcc import SHANGHAI
from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession, diy_task_name

ENTRY = 'https://wx.10086.cn/qwhdhub/goldeneggs/1025093012?A_C_CODE=RLnnD8f2p6'
BACK_URL = ENTRY + '&channelId=P00000003143#/'
SCOPE = 'qwhdhub:goldeneggs:1025093012'

SPEC = {
    'id': 'liaoning-draw', 'title': '辽宁充值先领券', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '做任务+抽奖', 'draw': '抽奖'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': '2027-01-01T00:00:00+08:00',
    'region': {'label': '辽宁移动', 'provinces': ('211',)},
    'note': '仅限辽宁移动实名号码；浏览任务换每日抽奖机会，邀请任务不代做。'
            '机会北京时间8点后刷新，奖品入APP我的卡券。',
    'extra_settings': {'auto_draw': ('bool', True, '自动抽奖')},
    'own_scopes': (SCOPE,),
}


class LiaoningDrawClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY, scope=SCOPE)

    def connect(self):
        return self.session.connect()

    def _tasks(self):
        data = self.session.call('/task/list', {'backUrl': BACK_URL}) or []
        if isinstance(data, dict):
            data = data.get('list') or data.get('tasks') or []
        return [t for t in data if isinstance(t, dict)]

    @staticmethod
    def _todo(tasks):
        return [t for t in tasks if t.get('taskStage') == 'UNDO'
                and t.get('type') in ('browse', 'hvb')]

    def _drawn_today(self):
        today = datetime.now(SHANGHAI).date().isoformat()
        return self.context.state_get('last_draw', '') == today

    def observe(self):
        tasks = self._tasks()
        todo = self._todo(tasks)
        done = self._drawn_today() and not todo
        return {'done': done, 'eligible': True,
                'summary': '今日已抽奖' if self._drawn_today()
                           else f'待做任务{len(todo)}个，今日未抽奖',
                'fields': {'任务总数': len(tasks), '待做任务':
                           '、'.join(diy_task_name(t) for t in todo) or '—',
                           '今日抽奖': '已抽' if self._drawn_today() else '未抽'},
                'remaining': None, 'prizes': []}

    def _finish(self, task, before_submit):
        url = str(task.get('url') or '')
        if task.get('type') == 'browse' and url.startswith('/qwhdhub/task/startBrowse'):
            before_submit()
            # Following the redirect to the target page registers the browse.
            self.session.session.get('https://wx.10086.cn' + url,
                                     timeout=(10, 25), allow_redirects=True)
            return True
        if task.get('type') == 'hvb' and url:
            target = url if url.startswith('https://') else 'https://wx.10086.cn' + url
            before_submit()
            self.session.session.post(target, json={}, timeout=(10, 25),
                                      allow_redirects=False)
            return True
        return False

    def _draw(self, before_submit):
        try:
            data = self.session.call('/lottery/lotterySafely', write=True,
                                     before_submit=before_submit)
        except ActivityError as error:
            if error.code == 'DO_TASK':
                return {'do_task': True}
            raise
        today = datetime.now(SHANGHAI).date().isoformat()
        self.context.state_set('last_draw', today)
        name = ''
        if isinstance(data, dict):
            name = str(data.get('prizeName') or '')
        if name:
            return {'prizes': [{'name': name, 'status': '已中奖（入我的卡券）'}],
                    'message': f'抽中{name}'}
        return {'prizes': [], 'message': '抽奖未中奖'}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        if kind == 'action':
            done = 0
            for task in self._todo(self._tasks()):
                if self._finish(task, before_submit):
                    done += 1
            if done:
                messages.append(f'已完成{done}个任务')
            if not self.context.settings.get('auto_draw', True):
                observation = self.observe()
                return {'done': observation['done'],
                        'message': '；'.join(messages) or '无可自动完成的任务。',
                        'prizes': [], 'observation': observation}
        result = self._draw(before_submit)
        if result.get('do_task'):
            # Server asks for one more task first: finish what is offered
            # and redraw exactly once, never loop.
            finished = 0
            for task in self._todo(self._tasks()):
                if self._finish(task, before_submit):
                    finished += 1
            if finished:
                messages.append(f'补做{finished}个任务后重抽')
                result = self._draw(before_submit)
            if result.get('do_task'):
                messages.append('官方提示需先完成任务，今日机会未使用')
                observation = self.observe()
                return {'done': False, 'message': '；'.join(messages),
                        'prizes': [], 'observation': observation}
        prizes.extend(result.get('prizes') or [])
        messages.append(result.get('message', ''))
        observation = self.observe()
        return {'done': True, 'message': '；'.join(m for m in messages if m),
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return LiaoningDrawClient(context)
