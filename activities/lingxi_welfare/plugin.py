"""Discoverable 灵犀福利官 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='lingxi_welfare',
                         template='lingxi_welfare.html', import_name=__name__)
