"""Discoverable 北京流量越用越多 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='bj_traffic_more',
                         template='bj_traffic_more.html', import_name=__name__)
