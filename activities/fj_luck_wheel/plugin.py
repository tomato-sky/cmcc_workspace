"""Discoverable 福建好礼大转盘 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='fj_luck_wheel',
                         template='fj_luck_wheel.html', import_name=__name__)
