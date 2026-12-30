"""Discoverable 福建一起消消乐 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='fj_xiaoxiaole',
                         template='fj_xiaoxiaole.html', import_name=__name__)
