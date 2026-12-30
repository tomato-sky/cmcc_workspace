"""幸运转转赚 (COC3 canvas xyzzz, activity 17926, to 2027-01-15).

One direct monthly draw plus one browse-my-rights task (3274) chance;
chances expire within the month and won prizes need receivePrize.
"""
from activities.activity_common.clients import CanvasActivityClient

ENTRY = ('https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/'
         'xyzzz?pageRecorded=true')

SPEC = {
    'id': 'lucky-spin', 'title': '幸运转转赚', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '浏览任务+抽奖', 'draw': '抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': '2026-11-18T00:00:00+08:00',
    'end_at': '2027-01-15T23:59:59+08:00',
    'note': '每月1次直接抽+浏览我的权益页1次，当月清零；活动至2027-01-15。',
    'extra_settings': {'auto_draw': ('bool', True, '自动抽奖并领奖')},
}


def make_client(context):
    return CanvasActivityClient(
        context, activity_id=17926, channel='P00000011939', entry=ENTRY,
        referer='xyzzz', wtac='P00000131356_', task_pages={3274: 'xyzzz'},
        task_names={3274: '浏览我的权益页'},
        page_visit=('P00000010835', 'wdqy'))
