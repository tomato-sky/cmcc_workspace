"""Discoverable 福建手气红包 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='fj_redpacket',
                         template='fj_redpacket.html', import_name=__name__)
