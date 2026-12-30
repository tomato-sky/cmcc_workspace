"""Discoverable 郑州移动微信签到 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='zhengzhou_sign',
                         template='zhengzhou_sign.html', import_name=__name__)
