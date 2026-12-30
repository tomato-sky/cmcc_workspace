"""周周有权益 (COC3 canvas zzcj2, activity 17765).

Monthly first-visit + weekly visit + nine browse tasks grant lottery
chances that expire within the month; chances are drawn and won prizes
claimed via receivePrize. Task/page mapping comes from the public
canvas layout's task buttons.
"""
from activities.activity_common.clients import CanvasActivityClient

ENTRY = ('https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/'
         'zzcj2?channelCode=P00000152631')
TASK_PAGES = {3144: 'wdqy', 3145: 'zzcj3', 3146: 'home', 3147: 'zzcj3',
              3148: 'szshhyy', 3149: 'jzhw', 3150: 'tjhw2025MALL',
              3151: 'newbojin', 3152: 'agzbj'}
TASK_NAMES = {3144: '浏览我的权益页', 3145: '浏览签到有礼活动',
              3146: '访问移动爱购商城', 3147: '浏览探索频道',
              3148: '逛甄选专区', 3149: '逛九州好物专区',
              3150: '逛19.9元特价专区', 3151: '浏览铂金会员页面',
              3152: '访问爱购直播间'}

SPEC = {
    'id': 'zhouzhou-rights', 'title': '周周有权益', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '浏览任务+抽奖', 'draw': '抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '月首访+周来访+浏览任务攒次数，当月清零；默认自动抽完并领奖。',
    'extra_settings': {'auto_draw': ('bool', True, '自动抽奖并领奖')},
}


def make_client(context):
    return CanvasActivityClient(
        context, activity_id=17765, channel='P00000152631', entry=ENTRY,
        referer='zzcj3', wtac='P00000153130_', task_pages=TASK_PAGES,
        task_names=TASK_NAMES, page_visit=('P00000152631', 'zzcj3'), scene=0)
