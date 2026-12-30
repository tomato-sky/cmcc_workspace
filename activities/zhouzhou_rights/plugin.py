"""Discoverable 周周有权益 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='zhouzhou_rights',
                         template='zhouzhou_rights.html', import_name=__name__)
