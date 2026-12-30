"""Discoverable 每日无忧签到·抽好礼 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='wuyou_signin',
                         template='wuyou_signin.html', import_name=__name__)
