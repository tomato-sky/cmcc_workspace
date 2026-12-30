"""Discoverable 周周打卡领话费 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='weekly_clockin',
                         template='weekly_clockin.html', import_name=__name__)
