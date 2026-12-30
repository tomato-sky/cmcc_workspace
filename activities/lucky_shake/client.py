"""好运摇一摇 (COC3 canvas ydagrdcjyyy, activity 17956).

Public layout: 2026-11-20 to 2027-02-28, monthly page-visit chance
plus a browse chance; won prizes are claimed via receivePrize. The
sibling 天天有权益 canvas (ydagrjh) shares this lottery with an
accumulate-sign task 3294, wired here as the sign gate.
"""
from activities.activity_common.clients import CanvasActivityClient

ENTRY = ('https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/'
         'ydagrdcjyyy?channelCode=P00000153130')

SPEC = {
    'id': 'lucky-shake', 'title': '好运摇一摇', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '签到+摇签抽奖', 'draw': '摇签抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': '2026-11-20T00:00:00+08:00',
    'end_at': '2027-02-28T23:59:59+08:00',
    'note': '每月进页面+浏览得摇签机会，活动至2027-02-28；默认自动抽并领奖。',
    'extra_settings': {'auto_draw': ('bool', True, '自动抽奖并领奖')},
}


def make_client(context):
    return CanvasActivityClient(
        context, activity_id=17956, channel='P00000153130', entry=ENTRY,
        referer='ydagrdcjyyy', sign_task_id=3294,
        page_visit=('P00000153130', 'ydagrdcjyyy'))
