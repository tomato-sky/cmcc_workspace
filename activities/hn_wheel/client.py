"""幸运转转转·湖南专属 (qwhdhub turntable 1026122929, 湖南移动限定).

入口由用户 2027-01-02 提供（中国移动 APP 首页湖南专属活动，奖品为
话费券），固定为 turntable 页，不再是可配置 diy-client 入口；链接中
的个人 SSO token 参数已剔除，绝不写入代码。会话绑定 own scope，
与其它活动隔离，清理范围在 platform_manager 登记。

客户端选型：复用 QwhdLotteryClient 的免费任务+抽奖，但按仓库唯一
turntable 先例（bj_weekend_wheel：POST /lottery/remain + GET
/lottery/lotterySafely）修正方法，并开启 tolerant_tasks——turntable
页可能没有 /task/list 与 /redeem/getUserChance，两者失败时降级为
无任务、只以官方 remain 为准抽奖；若页面确有免费浏览任务则照常
完成（邀请/充值/订购类不代做）。这样既不像纯 bj 版那样漏掉任务
换来的次数，也不会因任务接口不存在整页不可用。入口已确认但尚未
真账号验证；用户要求直接开自动，默认自动执行。
中奖奖品按话费券记入到账台账（category=phone_coupon），不依赖
奖品名是否含「话费」二字。
"""
from activities.activity_common.clients import QwhdLotteryClient

ENTRY = ('https://wx.10086.cn/qwhdhub/turntable/1026122929'
         '?A_C_CODE=t8xDaptrft&channelId=P00000132578&yx=1418420208')
SCOPE = 'qwhdhub:turntable:1026122929'

SPEC = {
    'id': 'hn-wheel', 'title': '幸运转转转·湖南专属', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '做任务+转盘抽奖', 'draw': '转盘抽奖'},
    'default_enabled': True, 'start_time': '08:20', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '湖南移动', 'provinces': ('731',)},
    'note': '仅限湖南移动号码，地区不符自动跳过；奖品为话费券。官方'
            '入口已固定接入（APP首页幸运转转转），但尚未真账号验证：'
            '默认自动执行，首次运行请留意次数/抽奖结果。邀请/充值/'
            '订购类任务不代做，抽奖只'
            '在官方剩余次数>0时进行，结果不确定不重放。',
    'extra_settings': {
        'auto_draw': ('bool', True, '自动转盘抽奖'),
    },
    'own_scopes': (SCOPE,),
}


class HnWheelClient(QwhdLotteryClient):
    """Turntable wheel whose prizes are 话费券 for the ledger."""

    def __init__(self, context):
        super().__init__(context, entry=ENTRY, scope=SCOPE,
                         tolerant_tasks=True, remain_method='POST',
                         draw_method='GET')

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
    return HnWheelClient(context)
