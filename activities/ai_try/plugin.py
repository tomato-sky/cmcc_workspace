"""Discoverable AI尝鲜专区 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='ai_try',
                         template='ai_try.html', import_name=__name__)
