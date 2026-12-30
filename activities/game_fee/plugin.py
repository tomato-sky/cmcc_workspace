"""Discoverable 玩游戏抽话费 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='game_fee',
                         template='game_fee.html', import_name=__name__)
