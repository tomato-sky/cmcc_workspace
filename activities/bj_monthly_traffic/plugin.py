"""Discoverable 北京月月赢流量 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='bj_monthly_traffic',
                         template='bj_monthly_traffic.html', import_name=__name__)
