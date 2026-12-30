"""网龄萌宠·江西专用（江西移动限定）.

星屿中心任务清单新增项，江西地区限定。2026-12-30 公开渠道未查到该
活动的官方入口与协议（江西移动网龄专区内活动，无公开脚本/线报），
因此入口做成设置项：填入官方活动页链接后，按官方 DIY 页面配置实时
发现任务/抽奖组件并完成免费任务。地区不符账号自动跳过、地区未确认
不自动探测；未配置入口时明确报卡点、默认不自动执行。
"""
from activities.activity_common.clients import ConfigurableDiyClient

SPEC = {
    'id': 'jx-netage-pet', 'title': '网龄萌宠·江西专用', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '做任务+领取/抽取', 'draw': '领取/抽取'},
    'default_enabled': False, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '江西移动', 'provinces': ('791',)},
    'note': '仅限江西移动号码，地区不符自动跳过。公开渠道未查到官方'
            '入口/协议（卡点）：请在「自动设置」填入官方活动页链接'
            '（wx.10086.cn/qwhdhub/diy-client/…）后手动运行确认，再开启'
            '自动。邀请/充值/订购类任务不代做。',
    'extra_settings': {
        'entry_url': ('str', '', '官方活动页链接（diy-client 入口）'),
        'auto_draw': ('bool', True, '自动领取/抽取'),
    },
    'own_scopes': (),
}


def make_client(context):
    return ConfigurableDiyClient(context, title=SPEC['title'])
