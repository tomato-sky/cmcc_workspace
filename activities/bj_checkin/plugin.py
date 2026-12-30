"""Discoverable 北京签到赢好礼 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='bj_checkin',
                         template='bj_checkin.html', import_name=__name__)
