"""Discoverable 幸运转转赚 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='lucky_spin',
                         template='lucky_spin.html', import_name=__name__)
