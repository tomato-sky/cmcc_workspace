"""Discoverable 移动云盘·趣玩AI activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='cloud_fun_ai',
                         template='cloud_fun_ai.html', import_name=__name__)
