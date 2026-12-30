"""Discoverable 天天砸金蛋 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='golden_eggs',
                         template='golden_eggs.html', import_name=__name__)
