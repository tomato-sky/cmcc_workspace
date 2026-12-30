"""7张0.39元话费兑换券 (qwhdhub DIY 1126123185).

The public activity entry is a DIY page whose task/lottery components are
discovered from the official page config at runtime. Reports describe one
0.39-yuan redemption coupon per day for seven days and note that winning is
probabilistic and some regions are unsupported, so this module never assumes
a prize: it finishes only free DIY tasks, and a draw is spent only when the
official remain counter reports a chance. Auto execution is off by default
because the campaign is a short-lived December promotion; enable it after a
manual run confirms the activity is still open for the account.
"""
from activities.activity_common.clients import DiyActivityClient

ENTRY = ('https://wx.10086.cn/qwhdhub/diy-client/1126123185'
         '?A_C_CODE=13utYoIh1q')

SPEC = {
    'id': 'coupon-39', 'title': '7×0.39话费券', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '完成任务+领取/抽取', 'draw': '领取/抽取'},
    'default_enabled': False, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '官方 DIY 页面实时发现任务/抽奖组件；据公开线报为连续7天每日1张0.39元兑换券、概率获得且部分地区不支持。默认不自动执行，先手动运行确认活动仍开放再开启。',
    'extra_settings': {},
}


def make_client(context):
    # auto_draw: a remain chance on this page is the daily coupon attempt;
    # chances do not accumulate across the seven days, so spending a
    # reported chance is the point of the module. The scheduler still
    # never replays an uncertain draw.
    return DiyActivityClient(context, activity_id='1126123185', entry=ENTRY,
                             auto_draw=True)
