"""Discoverable 幸运三日签 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='lucky_three',
                         template='lucky_three.html', import_name=__name__)
