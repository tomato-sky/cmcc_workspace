"""幸运转转转·湖南专属（湖南移动限定，奖品为话费券）.

2027-01-02 公开渠道核查：用户确认活动名「幸运转转转」，入口在
中国移动 APP 首页（湖南专属，奖品话费券）；但公开渠道未查到
入口链接、DIY activityId 或省公司 H5 域名；本地
参考资料（cmcc-compare）亦无湖南转盘协议。此前 LINUX DO 的湖南
流量券帖（2套*7张流量券）经用户纠正与本活动无关，不作为依据。
因此入口做成设置项：填入官方活动页链接后，按官方 DIY 页面配置
实时发现任务/转盘抽奖组件，完成免费任务并在官方剩余次数>0 时
抽奖。地区不符账号自动跳过、地区未确认不自动探测；未配置入口时
明确报 ENTRY_NOT_CONFIGURED、默认不自动执行，绝不猜接口、不伪造
完成。若官方入口不是 diy-client 形态，需提供链接后再适配。
中奖奖品按话费券记入到账台账（category=phone_coupon），不依赖
奖品名是否含「话费」二字。
"""
from activities.activity_common.clients import ConfigurableDiyClient

SPEC = {
    'id': 'hn-wheel', 'title': '幸运转转转·湖南专属', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '做任务+转盘抽奖', 'draw': '转盘抽奖'},
    'default_enabled': False, 'start_time': '08:20', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '湖南移动', 'provinces': ('731',)},
    'note': '仅限湖南移动号码，地区不符自动跳过；奖品为话费券。公开'
            '渠道未查到官方入口/activityId（卡点）：请在「自动设置」'
            '填入官方活动页链接（wx.10086.cn/qwhdhub/diy-client/…，'
            '或裸 activityId）后手动运行确认，再开启自动。邀请/充值/'
            '订购类任务不代做，抽奖只在官方剩余次数>0时进行，结果'
            '不确定不重放。',
    'extra_settings': {
        'entry_url': ('str', '', '官方活动页链接（diy-client 入口）'),
        'auto_draw': ('bool', True, '自动转盘抽奖'),
    },
    'own_scopes': (),
}


class HnWheelClient(ConfigurableDiyClient):
    """Configurable DIY wheel whose prizes are 话费券 for the ledger."""

    def perform(self, kind, payload, before_submit):
        result = super().perform(kind, payload, before_submit)
        for prize in result.get('prizes') or []:
            if isinstance(prize, dict):
                prize.setdefault('category', 'phone_coupon')
        observation = result.get('observation') or {}
        for prize in observation.get('prizes') or []:
            if isinstance(prize, dict):
                prize.setdefault('category', 'phone_coupon')
        return result


def make_client(context):
    return HnWheelClient(context, title=SPEC['title'])
