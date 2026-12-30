"""Discoverable 评价有礼 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='rate_gift',
                         template='rate_gift.html', import_name=__name__)
