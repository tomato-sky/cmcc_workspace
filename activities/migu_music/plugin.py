"""Discoverable 咪咕音乐 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='migu_music',
                         template='migu_music.html', import_name=__name__)
