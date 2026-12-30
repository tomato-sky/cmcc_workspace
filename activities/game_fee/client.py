"""玩游戏抽话费 weekly token tasks (qwhdhub DIY 1126090514).

No daily clock-in and no public lottery component for this page, so the
module completes the free weekly diyTask list and reports the remainder.
"""
from activities.activity_common.clients import QwhdSession, diy_task_name, finish_diy_tasks

ENTRY = 'https://wx.10086.cn/qwhdhub/diy-client/1126090514?A_C_CODE=aEvxYYAV3C&channelId=P00000119581'
COMPONENT = '7M6vIq0-TFMj5T-ZGjks'

SPEC = {
    'id': 'game-fee', 'title': '玩游戏抽话费', 'period': 'week', 'auto_kind': 'action',
    'actions': {'action': '完成本周代币任务'},
    'default_enabled': True, 'start_time': '08:05',
    'start_at': None, 'end_at': None,
    'note': '周任务周一刷新；抽奖组件官方未公开，本模块只做免费任务。',
    'extra_settings': {},
}


class GameFeeClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY)

    def connect(self):
        return self.session.connect()

    def observe(self):
        tasks = self.session.diy_tasks(COMPONENT)
        undo = [t for t in tasks if isinstance(t, dict) and t.get('taskStage') == 'UNDO']
        names = '、'.join(diy_task_name(t) or str(t.get('taskId')) for t in undo[:8])
        return {'done': not undo, 'eligible': True,
                'summary': f'本周待做任务{len(undo)}个' if undo else '本周任务已全部完成',
                'fields': {'任务总数': len(tasks), '待做任务': names or '—'},
                'remaining': len(undo), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        done, left = finish_diy_tasks(self.session, COMPONENT, before_submit=before_submit)
        observation = self.observe()
        message = f'已完成{done}个本周代币任务' if done else '本周无可自动完成的免费任务'
        if left:
            message += f'，仍有{len(left)}个待官方确认/需手动完成'
        return {'done': observation['done'], 'message': message,
                'prizes': [], 'observation': observation}


def make_client(context):
    return GameFeeClient(context)
