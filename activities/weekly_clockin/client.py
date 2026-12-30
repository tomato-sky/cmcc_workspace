"""周周打卡领话费 (qwhdhub DIY 1126095600) via generic DIY discovery."""
from activities.activity_common.clients import DiyActivityClient

SPEC = {
    'id': 'weekly-clockin', 'title': '周周打卡领话费', 'period': 'week', 'auto_kind': 'action',
    'actions': {'action': '完成本周任务', 'draw': '抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '组件与任务以官方页面配置实时发现为准；抽奖不自动消耗。',
    'extra_settings': {},
}


def make_client(context):
    return DiyActivityClient(context, activity_id='1126095600')
