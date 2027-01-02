"""Discoverable 幸运转转转·湖南专属 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='hn_wheel',
                         template='hn_wheel.html', import_name=__name__)
