"""灵犀聊天发送辅助：从旧口令红包模块剥离，供猜口令调度器独立使用。"""
from __future__ import annotations

import secrets
import uuid

from features.lingxi.client import CHAT_URL, chat_lines, parse_sse
from workspace.http_transport import CurlHttpVersion, requests

SDK_APPKEY = 'zgydAppSDK'
RANDOM_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghigklmnopqrstuvwxyz0123456789'


def _random_id(count: int) -> str:
    return ''.join(secrets.choice(RANDOM_CHARS) for _ in range(count))


def build_chat_payload(word: str, *, session_id: str = '', app_key: str = '') -> dict:
    """Build the official type=100 Auto chat payload for the Lingxi kouling entry."""
    ext = {
        'screenState': '0',
        'entranceType': '前置触点-灵犀口令红包',
        'envClass': '灵犀口令红包首页',
        'pCode': 'P00000146120',
        'userAsk': word,
        'messageType': 'recommend',
    }
    scene = {
        'brand': '',
        'initPageUrl': '',
        'latestPageUrl': '',
        'pageTitle': '',
        'pageType': '',
        'ext': ext,
    }
    if app_key:
        scene['appKey'] = app_key
    return {
        'sessionId': session_id or _random_id(32),
        'msg': word,
        'type': 100,
        'requestId': str(uuid.uuid4()),
        'tokenId': '',
        'extInfo': {
            'callId': 'lingxi' + _random_id(26),
            'device': {
                'netType': '',
                'osType': '',
                'appVersion': '',
                'phoneBrand': '',
            },
            'scene': scene,
            'productExplain': [],
            'orderExplain': [],
            'location': {},
            'uiState': 'FullScreen',
        },
        'videoEnabled': True,
        'inputType': 'Auto',
    }


__all__ = ['CHAT_URL', 'SDK_APPKEY', 'CurlHttpVersion', 'requests',
           'chat_lines', 'parse_sse', 'build_chat_payload']
