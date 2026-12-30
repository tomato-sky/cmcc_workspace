"""Discoverable 河南移动签到 activity routes."""
from activities.activity_common.base import make_register
from .client import SPEC, make_client

register = make_register(SPEC, make_client, folder='henan_sign',
                         template='henan_sign.html', import_name=__name__)
