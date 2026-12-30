"""Discoverable 周六游戏中心 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='game_center',
                         template='game_center.html', import_name=__name__)
