"""Discoverable 北京幸运摇色子 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='bj_lucky_dice',
                         template='bj_lucky_dice.html', import_name=__name__)
