"""Discoverable AI豆苗养成记 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='ai_seed',
                         template='ai_seed.html', import_name=__name__)
