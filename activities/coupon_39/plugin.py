"""Discoverable 7×0.39话费券 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='coupon_39',
                         template='coupon_39.html', import_name=__name__)
