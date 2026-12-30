"""Discoverable 北京周末转转乐 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='bj_weekend_wheel',
                         template='bj_weekend_wheel.html', import_name=__name__)
