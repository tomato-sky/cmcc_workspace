"""Discoverable 好运摇一摇 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='lucky_shake',
                         template='lucky_shake.html', import_name=__name__)
