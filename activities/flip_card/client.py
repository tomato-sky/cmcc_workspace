"""周周有好礼翻牌 (qwhdhub flipcard 1026120715).

Daily flip-card chances from free tasks, bound to its own qwhdhub
session scope. Invite/order tasks are never finished.
"""
from activities.activity_common.clients import QwhdLotteryClient

ENTRY = ('https://wx.10086.cn/qwhdhub/flipcard/1026120715'
         '?A_C_CODE=yleSITZwGk&channelId=P00000003140')
SCOPE = 'qwhdhub:flipcard:1026120715'

SPEC = {
    'id': 'flip-card', 'title': '周周有好礼翻牌', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '做任务+翻牌', 'draw': '翻牌抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '每日翻牌机会以官方接口为准，默认自动翻完；邀请/订购类不代做。',
    'extra_settings': {'auto_draw': ('bool', True, '自动翻牌抽奖')},
    'own_scopes': (SCOPE,),
}


def make_client(context):
    return QwhdLotteryClient(context, entry=ENTRY, scope=SCOPE)
