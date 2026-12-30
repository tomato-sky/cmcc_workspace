"""Discoverable 全民掼蛋挑战赛 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='guandan',
                         template='guandan.html', import_name=__name__)
