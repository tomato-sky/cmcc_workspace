"""天天砸金蛋 (qwhdhub goldeneggs 1026071510).

Browse tasks grant egg-smashing chances; the activity binds its own
qwhdhub session scope. Invite/order tasks are never finished.
"""
from activities.activity_common.clients import QwhdLotteryClient

ENTRY = ('https://wx.10086.cn/qwhdhub/goldeneggs/1026071510'
         '?A_C_CODE=HraVsPIWok')
SCOPE = 'qwhdhub:goldeneggs:1026071510'

SPEC = {
    'id': 'golden-eggs', 'title': '天天砸金蛋', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '浏览任务+砸金蛋', 'draw': '砸金蛋'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '浏览任务换砸蛋次数，默认自动砸完；邀请/订购类任务不代做。',
    'extra_settings': {'auto_draw': ('bool', True, '自动砸金蛋'),
                       },
    'own_scopes': (SCOPE,),
}


def make_client(context):
    return QwhdLotteryClient(context, entry=ENTRY, scope=SCOPE)
