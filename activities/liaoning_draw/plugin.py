"""Discoverable 辽宁充值先领券 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='liaoning_draw',
                         template='liaoning_draw.html', import_name=__name__)
