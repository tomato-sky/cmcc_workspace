"""Discoverable 日日领好礼 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='daily_gift',
                         template='daily_gift.html', import_name=__name__)
