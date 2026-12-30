"""Discoverable 网龄萌宠·江西专用 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='jx_netage_pet',
                         template='jx_netage_pet.html', import_name=__name__)
