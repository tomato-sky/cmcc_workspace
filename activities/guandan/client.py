"""全民掼蛋挑战赛抽奖 client (qwhdhub DIY 1126090514).

This is the same official page as 玩游戏抽话费.  That module finishes the
free weekly tasks; this module only reads the task list and spends the
official ``winRemain`` chances (``remain`` is always 0 on this page), so the
two modules never submit the same task twice.
"""
from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession, diy_task_name

ENTRY = ('https://wx.10086.cn/qwhdhub/diy-client/1126090514'
         '?A_C_CODE=aEvxYYAV3C&channelId=P00000119581')
COMPONENT = '7M6vIq0-TFMj5T-ZGjks'

SPEC = {
    'id': 'guandan', 'title': '全民掼蛋挑战赛', 'period': 'week', 'auto_kind': 'draw',
    'actions': {'draw': '使用抽奖机会'},
    'default_enabled': True, 'start_time': '08:20', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '与玩游戏抽话费共用同一活动页：周任务由该模块完成，本模块只抽奖；'
            '邀请好友任务不代做，未中即停。',
    'extra_settings': {'max_draws': ('int', 5, '单次最多抽奖次数')},
}


class GuandanClient:
    def __init__(self, context, *, session=None):
        self.context = context
        self.session = session or QwhdSession(context, entry=ENTRY)
        self._state = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        tasks = self.session.diy_tasks(COMPONENT)
        remain = self.session.diy_remain(COMPONENT) or {}
        if not isinstance(tasks, list) or not isinstance(remain, dict):
            raise ActivityError('官方掼蛋任务/抽奖次数格式异常。',
                                'UPSTREAM_FORMAT', 409)
        chances = remain.get('winRemain')
        if type(chances) is not int or chances < 0:
            # Older pages exposed the count as remain; accept it only when
            # winRemain is absent, never when it is explicitly present.
            chances = remain.get('remain') if 'winRemain' not in remain else None
        if type(chances) is not int or chances < 0:
            raise ActivityError('官方未返回有效抽奖机会次数。',
                                'UPSTREAM_FORMAT', 409)
        self._state = {'tasks': tasks, 'chances': chances}
        return self._state

    def observe(self):
        state = self._load()
        undo = [t for t in state['tasks']
                if isinstance(t, dict) and t.get('taskStage') == 'UNDO']
        names = '、'.join(diy_task_name(t) or str(t.get('taskId')) for t in undo[:8])
        chances = state['chances']
        return {'done': chances == 0, 'eligible': True,
                'summary': f'本周抽奖机会{chances}次，待做任务{len(undo)}个',
                'fields': {'抽奖机会(winRemain)': chances,
                           '任务总数': len(state['tasks']),
                           '待做任务': names or '—',
                           '说明': '周任务由玩游戏抽话费模块完成'},
                'remaining': chances, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        state = self._load()
        budget = min(state['chances'],
                     max(0, int(self.context.settings.get('max_draws', 5))))
        prizes, messages = [], []
        for _ in range(budget):
            try:
                data = self.session.diy_draw(COMPONENT, before_submit=before_submit)
            except ActivityError as error:
                if error.code == 'NOT_WON':
                    messages.append('抽奖未中奖，已停止')
                    break
                raise
            rows = data if isinstance(data, list) else []
            name = rows[0].get('prizeName') if rows and isinstance(rows[0], dict) else ''
            if not name:
                messages.append('抽奖未中奖，已停止')
                break
            prizes.append({'name': str(name), 'status': '已中奖'})
        if prizes:
            messages.insert(0, f'已抽中{len(prizes)}次')
        if not budget:
            messages.append('本周暂无抽奖机会，先完成周任务后再查询')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '本周抽奖已处理。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return GuandanClient(context)
