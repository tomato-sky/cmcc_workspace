"""Discoverable 北京E豆小店 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='bj_ebean_shop',
                         template='bj_ebean_shop.html', import_name=__name__)
