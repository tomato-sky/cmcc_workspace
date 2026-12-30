"""AI尝鲜专区 (qwhdhub DIY 1126057252) via generic DIY discovery.

Free browse tasks are finished from the official page config; the
free draw is manual-only so chances are never spent automatically.
"""
from activities.activity_common.clients import DiyActivityClient

ENTRY = ('https://wx.10086.cn/qwhdhub/diy-client/1126057252'
         '?A_C_CODE=pekBDIovWD&channelId=P00000118845&yx=1601574001')

SPEC = {
    'id': 'ai-try', 'title': 'AI尝鲜专区', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '完成免费任务', 'draw': '抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '组件与任务以官方页面配置实时发现为准；抽奖不自动消耗。',
    'extra_settings': {},
}


def make_client(context):
    return DiyActivityClient(context, activity_id='1126057252', entry=ENTRY)
