"""Discoverable 移动云盘·补领收益 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='cloud_boost',
                         template='cloud_boost.html', import_name=__name__)
