"""每日无忧签到·抽好礼.

星屿中心任务清单新增项。2026-12-30 公开渠道（网页/GitHub/线报）未查到
该活动的官方入口与协议，无法像 coupon-39 那样写死 DIY activity id；
因此入口做成设置项：填入官方活动页链接后，按官方 DIY 页面配置实时
发现签到任务/抽奖组件，完成免费任务并在官方剩余次数>0 时抽好礼。
未配置入口时明确报卡点、默认不自动执行，绝不伪造完成。
"""
from activities.activity_common.clients import ConfigurableDiyClient

SPEC = {
    'id': 'wuyou-signin', 'title': '每日无忧签到·抽好礼', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '签到+抽好礼', 'draw': '抽好礼'},
    'default_enabled': False, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '公开渠道未查到官方入口/协议（卡点）：请在「自动设置」填入'
            '官方活动页链接（wx.10086.cn/qwhdhub/diy-client/…）后手动运行'
            '确认，再开启自动。邀请/充值/订购类任务不代做，抽奖只在官方'
            '剩余次数>0时进行，结果不确定不重放。',
    'extra_settings': {
        'entry_url': ('str', '', '官方活动页链接（diy-client 入口）'),
        'auto_draw': ('bool', True, '自动抽好礼'),
    },
    'own_scopes': (),
}


def make_client(context):
    return ConfigurableDiyClient(context, title=SPEC['title'])
