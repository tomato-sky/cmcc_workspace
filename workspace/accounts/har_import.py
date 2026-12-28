"""从中国移动 App 抓包（HAR）导入登录态（纯离线解析，不联网）。

HAR 需要包含一次已登录态下 App 发出的请求（请求体是 x-qen 14 加密的 JSON，
里面带 ``xk`` 设备凭据）。解析出手机号、APP Cookie、设备上下文和省市后，
得到一份可直接交给 ``AppLoginSession.from_credentials`` 的快照。

    from workspace.accounts.har_import import from_har, import_into_pool

    snapshot = from_har(r'D:\\capture.har')      # 只解析，不写任何东西
    import_into_pool(pool, r'D:\\capture.har')   # 写入账号池（按手机号独立存储）
"""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .login import IV_14, REQUEST_KEY_14, RESPONSE_KEY_14

_BASE64 = re.compile(r'^[A-Za-z0-9+/=\r\n]+$')
_PHONE = re.compile(r'1[3-9]\d{9}')
_PHONE_FIELDS = ('refreshToken', 'userName', 'cellNum', 'phone', 'tel', 'loginName')
_CONTEXT_FIELDS = ('refreshToken', 'validityTerm', 'device_id', 'deviceId', 'imei', 'androidId')


def _aes_decrypt(text: str, key: bytes) -> str:
    raw = base64.b64decode(re.sub(r'\s+', '', text))
    if not raw or len(raw) % 16:
        raise ValueError('not an AES-CBC block payload')
    dec = Cipher(algorithms.AES(key), modes.CBC(IV_14)).decryptor()
    data = dec.update(raw) + dec.finalize()
    pad = data[-1]
    if 1 <= pad <= 16 and data[-pad:] == bytes([pad]) * pad:
        data = data[:-pad]
    return data.decode('utf-8', 'replace')


def _try_json(text: str):
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _decrypt_body(text: str):
    """解密一个 x-qen 14 请求体；不是加密 JSON（或密钥不对）时返回 None。"""
    text = (text or '').strip()
    if not text or not _BASE64.match(text):
        return None
    try:
        return _try_json(_aes_decrypt(text, REQUEST_KEY_14))
    except Exception:
        return None


def _decrypt_response(text: str):
    text = (text or '').strip()
    if not text:
        return None
    try:
        return _try_json(_aes_decrypt(text, RESPONSE_KEY_14))
    except Exception:
        return _try_json(text)


def _cookie_of(entry) -> str:
    for header in (entry.get('request') or {}).get('headers') or []:
        if str(header.get('name', '')).lower() == 'cookie':
            return str(header.get('value') or '')
    return ''


def _har_dict(source) -> dict:
    if isinstance(source, dict):
        return source
    text = Path(source).read_text('utf-8', 'replace').lstrip('\ufeff')
    har = json.loads(text)
    if not isinstance(har, dict) or 'log' not in har:
        raise ValueError('不是有效的 HAR 文件。')
    return har


def from_har(source) -> dict:
    """解析 HAR，返回 AppLoginSession.from_credentials 可用的快照。

    返回：{'phone', 'cookie', 'profile': {'provinceCode', 'cityCode'}, 'app_context': {...}}
    校验不过会抛 ValueError（不会写入任何地方）。
    """
    har = _har_dict(source)
    entries = ((har.get('log') or {}).get('entries') or [])
    chosen = None
    for index, entry in enumerate(entries):
        body = _decrypt_body(((entry.get('request') or {}).get('postData') or {}).get('text') or '')
        if body and body.get('xk'):
            chosen = (index, entry, body)
    if chosen is None:
        raise ValueError('HAR 里没有找到带 xk 的登录请求；请在抓包时先打开一次 App 首页或「我的」。')
    index, entry, device = chosen

    phone = ''
    for field in _PHONE_FIELDS:
        value = device.get(field)
        if isinstance(value, (str, int)) and _PHONE.fullmatch(str(value)):
            phone = str(value)
            break

    # 响应里可能带登录后的手机号 / refreshToken。
    response = _decrypt_response(
        (((entry.get('response') or {}).get('content') or {}).get('text') or ''))
    if response:
        body = response.get('rspBody')
        if isinstance(body, str):
            body = _try_json(body)
        if isinstance(body, dict):
            if _PHONE.fullmatch(str(body.get('userName') or '')):
                phone = phone or str(body['userName'])
            if body.get('refreshToken'):
                device.setdefault('refreshToken', body['refreshToken'])
            if _PHONE.fullmatch(str(body.get('cellNum') or '')):
                phone = phone or str(body['cellNum'])

    # 后续请求的信封里带 tel / prov / city，取最新一条可用值。
    province = city = ''
    for later in entries[index:]:
        body = _decrypt_body(((later.get('request') or {}).get('postData') or {}).get('text') or '')
        if not body:
            continue
        if not phone and _PHONE.fullmatch(str(body.get('tel') or '')):
            phone = str(body['tel'])
        prov = str(body.get('prov') or '')
        city_value = str(body.get('city') or '')
        if re.fullmatch(r'\d{2,4}', prov) and re.fullmatch(r'\d{2,6}', city_value):
            province, city = prov, city_value

    # Cookie：优先取带 JSESSIONID 的请求（含登录体那条之后可能轮换过）。
    cookie = ''
    for later in entries[index:]:
        candidate = _cookie_of(later)
        if 'JSESSIONID=' in candidate:
            cookie = candidate
    if not cookie and 'JSESSIONID=' in _cookie_of(entry):
        cookie = _cookie_of(entry)
    if not cookie:
        for later in entries:
            candidate = _cookie_of(later)
            if 'JSESSIONID=' in candidate:
                cookie = candidate
                break

    if not phone:
        raise ValueError('HAR 里没有识别到 11 位手机号，请确认抓包包含登录后的请求。')
    if not cookie:
        raise ValueError('HAR 里没有识别到 APP Cookie（JSESSIONID），请抓一次带登录态的请求。')

    context = {name: device[name] for name in _CONTEXT_FIELDS if device.get(name)}
    context['xk'] = str(device['xk'])
    context.setdefault('device_id', str(device.get('deviceId') or device.get('imei') or '')[:16])
    return {'phone': phone, 'cookie': cookie,
            'profile': {'provinceCode': province, 'cityCode': city},
            'app_context': context}


def import_into_pool(pool, source, *, name: str = '') -> dict:
    """解析 HAR 并写入账号池；同名手机号会更新该账号，不会动其他账号。"""
    snapshot = from_har(source)
    pool.remember(snapshot['phone'], snapshot['cookie'], snapshot['profile'], '',
                  name=name, app_context=snapshot['app_context'])
    return snapshot
