"""Discoverable 福建养成游戏 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='fj_cultivate',
                         template='fj_cultivate.html', import_name=__name__)
