"""Discoverable 福建流量银行 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='fj_flow_bank',
                         template='fj_flow_bank.html', import_name=__name__)
