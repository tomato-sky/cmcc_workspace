"""Discoverable 移动爱家年末狂欢季 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='aim_family',
                         template='aim_family.html', import_name=__name__)
