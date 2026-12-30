"""Discoverable 漳州翻卡抽奖 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='fj_zhangzhou_flip',
                         template='fj_zhangzhou_flip.html', import_name=__name__)
