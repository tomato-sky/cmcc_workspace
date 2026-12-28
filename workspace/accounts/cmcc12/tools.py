"""账号管理工具层：卡片墙/导入/换票/执行调用/导出/解密/诊断/会话票据。

全部账号读写走工作站共享池 UnifiedLogins，不建第二套账号存储；
cmcc12 独有字段（设备身份、来源、换票计数等）存 app_context['tools']
与 app_context['cmcc12']，随账号凭据加密。所有对外视图脱敏。
网络动作集中在本模块函数，测试可 monkeypatch；导入默认不联网。
"""
from __future__ import annotations

import copy
import json
import re
import time
import urllib.parse

from workspace.accounts.login import AppLoginError
from . import cmcc_app2
from .adapter import _ensure_configured, _mask, cmcc12_refresh, device_pool_status

DEFAULT_ACT_URL = 'https://wx.10086.cn/qwhdhub/qwhdmark/1021122301'
_PHONE = re.compile(r'1[3-9][0-9]{9}')


def mask_phone(phone):
    phone = str(phone or '')
    return phone[:3] + '****' + phone[-4:] if len(phone) == 11 else phone


def _tools_ctx(saved):
    return (saved.app_context or {}).get('tools') or {}


def account_view(saved):
    ctx = saved.app_context or {}
    ident = (ctx.get('cmcc12') or {}).get('identity') or {}
    tools = _tools_ctx(saved)
    xk = str(ident.get('xk') or '')
    if saved.status == 'active' and saved.cookie:
        status, text = 'ok', '可用'
    elif saved.status == 'login_required':
        status, text = 'pending', '待确认'
    else:
        status, text = 'invalid', '已失效'
    return {
        'id': saved.id, 'name': saved.name, 'phone_masked': mask_phone(saved.phone),
        'status': status, 'status_text': text,
        'province_code': str((saved.profile or {}).get('provinceCode') or ''),
        'city_code': str((saved.profile or {}).get('cityCode') or ''),
        'has_xk': bool(xk), 'xk_mask': _mask(xk, 10) if xk else '',
        'has_session': bool(saved.cookie and 'JSESSIONID=' in saved.cookie),
        'refresh_count': int(tools.get('refresh_count') or 0),
        'source': str(tools.get('source') or ''),
        'last_action': str(tools.get('last_action') or ''),
        'last_note': str(tools.get('last_note') or ''),
        'created_at': saved.created_at, 'checked_at': saved.checked_at,
    }


def accounts_payload(unified):
    with unified.lock:
        records = list(unified.records.values())
    accounts = [account_view(r) for r in records]
    stats = {'total': len(accounts),
             'ok': sum(a['status'] == 'ok' for a in accounts),
             'pending': sum(a['status'] == 'pending' for a in accounts),
             'invalid': sum(a['status'] == 'invalid' for a in accounts)}
    return {'accounts': accounts, 'stats': stats}


def _decrypt_envelope(text):
    from .cmcc_apptoken_sim import CRYPT, aes_cbc_decrypt
    plain = aes_cbc_decrypt((text or '').strip(), CRYPT['KEY_14'], CRYPT['CRYPT_14_IV'])
    obj = json.loads(plain)
    if not isinstance(obj, dict):
        raise ValueError('解密结果不是对象')
    return obj


def decrypt_body_view(body_b64):
    if not (body_b64 or '').strip():
        raise AppLoginError('加密请求体为空。')
    try:
        obj = _decrypt_envelope(body_b64)
    except Exception as exc:
        raise AppLoginError(f'解密失败：{exc}。确认粘贴的是 request body 原文。') from exc
    hide = {'devToken', 't', 'reqBody', 'imei', 'ak', 'cid', 'ctid'}
    fields = []
    for k in sorted(obj):
        v = obj.get(k)
        if isinstance(v, dict):
            fields.append({'k': k, 'v': '{%d 个字段}' % len(v), 'kind': 'obj'})
        elif k in hide:
            fields.append({'k': k, 'v': '<一次性字段, len=%d>' % len(str(v)), 'kind': 'hide'})
        elif k == 'xk':
            fields.append({'k': k, 'v': _mask(str(v), 16), 'kind': 'secret'})
        elif k in ('tel', 'phone'):
            fields.append({'k': k, 'v': mask_phone(str(v)), 'kind': 'secret'})
        else:
            s = str(v)
            fields.append({'k': k, 'v': s if len(s) <= 40 else s[:37] + '...', 'kind': 'text'})
    return {'ok': True, 'fields': fields}


def _identity_from_envelope(obj):
    ident = {k: obj.get(k, '') for k in (*cmcc_app2.TOP_FIELDS, 'ak', 'cid', 'ctid')}
    rb = obj.get('reqBody') or {}
    if isinstance(rb, dict) and rb.get('devToken'):
        ident['devToken'] = rb['devToken']
    ident.setdefault('devToken', '')
    ident['pageUrl'] = (rb.get('pageUrl') if isinstance(rb, dict) else '') or 'CT00033'
    ident['origin'] = 'import'
    ident['pool_key'] = 'har'
    ident['label'] = '导入设备 · %s %s' % (ident.get('sb') or '?', ident.get('sn') or '?')
    ident['key'] = 'har:' + str(ident.get('xk') or '')[:10]
    ident['with_devtoken'] = bool(ident.get('devToken'))
    return ident


def parse_har_account(har_text):
    """本地解析 HAR：身份 + 手机号/省市 + 最新 app 会话 cookie（不联网）。"""
    try:
        har = json.loads((har_text or '').lstrip('\ufeff').strip())
    except Exception as exc:
        raise AppLoginError(f'HAR 解析失败（文件可能不完整）：{exc}') from exc
    entries = ((har.get('log') or {}).get('entries') or []) if isinstance(har, dict) else []
    if not entries:
        raise AppLoginError('HAR 里没有请求记录。')
    best = None
    cookie = ''
    for e in entries:
        if not isinstance(e, dict):
            continue
        req = e.get('request') or {}
        url = req.get('url') or ''
        # 最新 app 会话：响应 Set-Cookie 或请求 Cookie 中的 JSESSIONID+UID
        for headers in ((e.get('response') or {}).get('headers') or [],
                        req.get('headers') or []):
            for h in headers:
                if str(h.get('name', '')).lower() in ('set-cookie', 'cookie'):
                    v = str(h.get('value') or '')
                    js = re.search(r'JSESSIONID=([^;,]+)', v)
                    uid = re.search(r'(?:^|[;,]\s*)UID=([^;,]+)', v)
                    host = (urllib.parse.urlsplit(url).hostname or '').lower()
                    if js and uid and (host == '10086.cn' or host.endswith('.10086.cn')):
                        ticket = re.search(r'ticketID=([^;,]+)', v)
                        cookie = (f'JSESSIONID={js.group(1)}; UID={uid.group(1)}; '
                                  f'Comment=SessionServer-unity; Path=/;HTTPOnly; '
                                  f'ticketID={ticket.group(1) if ticket else "POD9"}; Secure')
        text = (req.get('postData') or {}).get('text') or ''
        if len(text) < 50:
            continue
        try:
            obj = _decrypt_envelope(text)
        except Exception:
            continue
        if obj.get('xk') and len(str(obj['xk'])) >= 32:
            score = (2 if '/uam' in urllib.parse.urlsplit(url).path.lower() else 0) \
                + (1 if _PHONE.fullmatch(str(obj.get('tel') or '')) else 0)
            if best is None or score >= best[0]:
                best = (score, obj)
    if best is None:
        raise AppLoginError('HAR 里没有找到含 xk 的加密请求（需要 App 登录/业务请求抓包）。')
    obj = best[1]
    return {'identity': _identity_from_envelope(obj),
            'phone': str(obj.get('tel') or '') if _PHONE.fullmatch(str(obj.get('tel') or '')) else '',
            'province': str(obj.get('prov') or ''), 'city': str(obj.get('city') or ''),
            'cookie': cookie}


def _save_identity_to_pool(ident):
    """身份进设备池（本地落盘，不联网探测）。"""
    _ensure_configured()
    with cmcc_app2.POOL_LOCK:
        items = cmcc_app2.load_har_identities()
        items = [i for i in items if str(i.get('xk')) != str(ident.get('xk'))]
        entry = {k: v for k, v in ident.items() if not k.startswith('_')}
        entry['imported_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        items.insert(0, entry)
        cmcc_app2.save_har_identities(items)


def import_account(unified, payload):
    payload = payload or {}
    phone = str(payload.get('phone') or '').strip()
    province = str(payload.get('province') or '').strip()
    city = str(payload.get('city') or '').strip()
    name = str(payload.get('name') or '').strip()[:40]
    ident, cookie, source = {}, '', ''
    if (payload.get('har_text') or '').strip():
        parsed = parse_har_account(payload['har_text'])
        ident, cookie, source = parsed['identity'], parsed['cookie'], 'har-import'
        phone = phone or parsed['phone']
        province = province or parsed['province']
        city = city or parsed['city']
    elif (payload.get('body_b64') or '').strip():
        try:
            obj = _decrypt_envelope(payload['body_b64'])
        except Exception as exc:
            raise AppLoginError(f'加密请求体解密失败：{exc}') from exc
        if not obj.get('xk'):
            raise AppLoginError('解密结果不含 xk，确认粘贴的是登录请求体。')
        ident, source = _identity_from_envelope(obj), 'body-import'
        phone = phone or (str(obj.get('tel') or '') if _PHONE.fullmatch(str(obj.get('tel') or '')) else '')
        province = province or str(obj.get('prov') or '')
        city = city or str(obj.get('city') or '')
    elif (payload.get('xk') or '').strip():
        xk = str(payload['xk']).strip()
        if len(xk) < 32:
            raise AppLoginError('xk 长度不正确，请粘贴完整 xk。')
        _ensure_configured()
        with cmcc_app2.POOL_LOCK:
            base = copy.deepcopy(cmcc_app2.load_identity() or {})
        ident = {k: base.get(k, '') for k in (*cmcc_app2.TOP_FIELDS, 'ak', 'devToken', 'pageUrl')}
        ident.update(xk=xk, origin='xk-import', pool_key='har',
                     label='导入设备 · xk', key='har:' + xk[:10],
                     with_devtoken=bool(ident.get('devToken')))
        source = 'xk-import'
    else:
        raise AppLoginError('三种填法任选其一：粘贴 xk、加密请求体或整个 HAR。')
    if not _PHONE.fullmatch(phone):
        raise AppLoginError('缺少有效手机号，请在导入表单填写 11 位号码。')
    _save_identity_to_pool(ident)
    profile = {}
    if province:
        profile['provinceCode'] = province
    if city:
        profile['cityCode'] = city
    existing = unified.get(phone)
    context = copy.deepcopy(existing.app_context) if existing else {}
    context.update(login_method='cmcc12', refreshed_at=time.time(),
                   cmcc12={'pool_key': ident.get('key') or 'har',
                           'label': ident.get('label') or '',
                           'origin': ident.get('origin') or '',
                           'identity': ident})
    tools = dict(context.get('tools') or {})
    tools.update(source=source, last_action='import',
                 last_note='已导入，待换票确认' if not cookie else '已导入（含会话）')
    context['tools'] = tools
    saved = unified.remember(phone, cookie or (existing.cookie if existing else ''),
                             profile or (existing.profile if existing else {}),
                             existing.token if existing else '', name,
                             app_context=context,
                             status='active' if (cookie or (existing and existing.cookie))
                             else 'login_required')
    return {'ok': True, 'message': '账号已导入共享池' + ('（含会话）' if cookie else '（待换票）'),
            'account': account_view(saved)}


def _update_tools(unified, saved, **fields):
    with unified.lock:
        tools = dict((saved.app_context or {}).get('tools') or {})
        tools.update(fields)
        saved.app_context = {**(saved.app_context or {}), 'tools': tools}
        unified.save()


def refresh_account(unified, saved, *, transport=None):
    """一键换票（单账号）：autoLogin 铸新会话并更新共享池。"""
    snapshot = unified.credentials(saved.id)
    try:
        renewed = cmcc12_refresh(snapshot, transport=transport)
    except Exception as exc:
        _update_tools(unified, saved, last_action='refresh_failed',
                      last_note=str(exc)[:160])
        return {'id': saved.id, 'phone_masked': mask_phone(saved.phone),
                'ok': False, 'error': str(exc)}
    context = renewed['app_context']
    tools = dict(context.get('tools') or {}) if isinstance(context.get('tools'), dict) else {}
    try:
        count = int(tools.get('refresh_count') or 0)
    except (TypeError, ValueError):
        count = 0
    tools.update(refresh_count=count + 1,
                 last_action='refresh_ok', last_note='换票成功')
    context['tools'] = tools
    # 持 phone_lock 写回并校验版本：期间重登录/退出/另一路换票则放弃覆盖。
    with unified.phone_lock(saved.phone):
        with unified.lock:
            current = unified.records.get(saved.phone)
            if current is None or current.id != saved.id:
                return {'id': saved.id, 'phone_masked': mask_phone(saved.phone),
                        'ok': False, 'error': '账号已退出或变更，换票结果未写入。'}
            if current.credential_revision != snapshot.get('credential_revision'):
                return {'id': saved.id, 'phone_masked': mask_phone(saved.phone),
                        'ok': False, 'error': '账号凭据刚更新，换票结果未覆盖，请重试。'}
            # 合并期间更新的 tools/lingxi 字段，避免旧 context 回滚。
            live_tools = (current.app_context or {}).get('tools')
            if isinstance(live_tools, dict):
                merged = {**live_tools, **tools}
                merged['refresh_count'] = max(count + 1,
                                              int(live_tools.get('refresh_count') or 0)
                                              if str(live_tools.get('refresh_count') or '').isdigit() else 0)
                context['tools'] = merged
            current.cookie = renewed['cookie']
            current.app_context = context
            if renewed.get('profile'):
                current.profile = {**current.profile, **renewed['profile']}
            current.status, current.message = 'active', ''
            current.checked_at = time.time()
            current.credential_revision += 1
            unified.credential_revisions[current.phone] = current.credential_revision
            unified.save()
    return {'id': saved.id, 'phone_masked': mask_phone(saved.phone), 'ok': True, 'error': ''}


def refresh_accounts(unified, login_id=None, *, transport=None):
    with unified.lock:
        records = list(unified.records.values())
    if login_id:
        records = [r for r in records if r.id == login_id]
        if not records:
            raise AppLoginError('账号不存在，请刷新列表。')
    results = []
    for r in records:
        try:
            results.append(refresh_account(unified, r, transport=transport))
        except Exception as exc:  # 单账号异常不中断整批
            results.append({'id': r.id, 'phone_masked': mask_phone(r.phone),
                            'ok': False, 'error': str(exc)[:160]})
    success = sum(r['ok'] for r in results)
    return {'ok': success == len(results), 'total': len(results),
            'success': success, 'results': results}


def _validate_act_url(act_url):
    url = (act_url or DEFAULT_ACT_URL).strip()
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or '').lower()
    if (parts.scheme != 'https' or parts.username or parts.password
            or parts.port not in (None, 443)
            or not (host == '10086.cn' or host.endswith('.10086.cn'))):
        raise AppLoginError('活动 URL 只允许 https://*.10086.cn 域。')
    return url


def _sso_session(saved, act_url, *, http=None):
    """app_token → SSO → QWHD_SESSION_TOKEN + jwt（脱敏返回）。"""
    from .cmcc_apptoken_sim import BASE, SSO_LOGIN, UA_WEB, get_setcookies, http_req
    http = http or http_req
    if not saved.cookie or 'JSESSIONID=' not in saved.cookie:
        raise AppLoginError('账号缺少有效会话，请先换票或重新登录。')
    province = str((saved.profile or {}).get('provinceCode') or '851')
    city = str((saved.profile or {}).get('cityCode') or '0852')
    u1 = SSO_LOGIN + '?dlwmh=true&actUrl=' + urllib.parse.quote(act_url, safe='')
    _s, _h, b1 = http('GET', u1, {'User-Agent': UA_WEB,
                                  'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8'})
    m = re.search(r"loginPath\s*=\s*'([^']+)'", b1 or '')
    if not m:
        raise AppLoginError('SSO 未返回 loginPath，活动页地址可能已失效。')
    sid = m.group(1)
    if not re.fullmatch(r'/[A-Za-z0-9_\-./?=&%]+', sid) or '..' in sid:
        raise AppLoginError('SSO 返回的 loginPath 异常，已拒绝。')
    payload = {'jwtToken': None, 'token': saved.cookie, 'provinceCode': province,
               'cityCode': city, 'userCheckId': format(int(saved.phone), 'x'),
               'carrierOperator': '002', 'appVersionCode': '12.5.6', 'took': 150}
    _s2, _h2, b2 = http('POST', BASE + '/qwhdsso' + sid, {
        'Content-Type': 'application/json;charset=UTF-8', 'User-Agent': UA_WEB,
        'Origin': BASE, 'Referer': u1, 'Accept': '*/*',
        'X-Requested-With': 'com.greenpoint.android.mc10086.activity',
    }, json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode())
    try:
        d2 = json.loads(b2)
    except Exception as exc:
        raise AppLoginError('appTokenLogin 响应异常。') from exc
    if d2.get('code') != 'SUCCESS':
        raise AppLoginError(f"appTokenLogin 失败：{d2.get('code')} {d2.get('msg') or ''}".strip())
    data = d2.get('data') or {}
    jwt, jump = data.get('jwt') or '', data.get('url') or ''
    session_token, max_age = '', ''
    if jump:
        jump = _validate_act_url(jump)  # 服务端 jump 同样过白名单，防 SSRF
        _s3, h3, _b3 = http('GET', jump, {'User-Agent': UA_WEB,
                                          'Accept': 'text/html,*/*;q=0.8'})
        sc = get_setcookies(h3)
        mt = re.search(r'QWHD_SESSION_TOKEN=([^;]+)', sc or '')
        if mt:
            session_token = mt.group(1)
            max_age = (re.search(r'QWHD_SESSION_TOKEN=[^;]+;Max-Age=(\d+)', sc or '')
                       or [None, ''])[1]
    return {'sid': sid, 'jwt': jwt, 'jump': jump,
            'session_token': session_token, 'max_age': max_age}


def _redact(value):
    if isinstance(value, dict):
        return {k: ('<len=%d>' % len(str(v)) if re.search(
            r'token|cookie|session|jwt|xk|jsession|ticket|uid|sid|auth|secret|password|imei|cid|ctid', k, re.I) and v else _redact(v))
            for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r'(JSESSIONID|UID|ticketID|QWHD_SESSION_TOKEN)=[^;,\s]+',
                       r'\1=<redacted>', value)
        value = re.sub(r'([?&](?:token|jwt|sid|auth|ticket|session)[^=\s]*=)[^&\s]+',
                       r'\1<redacted>', value, flags=re.I)
        value = re.sub(r'eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]+',
                       '<jwt-redacted>', value)
        value = re.sub(r'1[3-9][0-9]{9}',
                       lambda m: mask_phone(m.group(0)), value)
    return value


def run_activity(unified, saved, act_url, *, http=None):
    """执行调用：换活动会话后请求活动 URL，返回脱敏结果。"""
    from .cmcc_apptoken_sim import UA_WEB, http_req
    http = http or http_req
    url = _validate_act_url(act_url)
    sso = _sso_session(saved, url, http=http)
    headers = {'User-Agent': UA_WEB, 'Accept': 'text/html,application/json,*/*;q=0.8'}
    if sso['session_token']:
        headers['Cookie'] = 'QWHD_SESSION_TOKEN=' + sso['session_token']
    status, _h, body = http('GET', url, headers)
    _update_tools(unified, saved, last_action='run',
                  last_note=f'执行调用 HTTP {status}')
    try:
        result = json.loads(body)
    except Exception:
        result = {'body_preview': str(body or '')[:2000]}
    return {'ok': status == 200, 'status': status,
            'result': _redact(result),
            'session': {'has_session_token': bool(sso['session_token']),
                        'max_age': sso['max_age'], 'has_jwt': bool(sso['jwt'])},
            'error': '' if status == 200 else f'活动页 HTTP {status}'}


def account_session(saved, action, act_url='', *, http=None):
    """sid / H5 token / 用户信息（按账号，脱敏）。"""
    from .cmcc_apptoken_sim import BASE, UA_WEB, http_req
    http = http or http_req
    url = _validate_act_url(act_url)
    if action == 'sid':
        from .cmcc_apptoken_sim import SSO_LOGIN
        u1 = SSO_LOGIN + '?dlwmh=true&actUrl=' + urllib.parse.quote(url, safe='')
        status, _h, body = http('GET', u1, {'User-Agent': UA_WEB})
        m = re.search(r"loginPath\s*=\s*'([^']+)'", body or '')
        sid = m.group(1) if m else ''
        return {'ok': bool(sid), 'status': status,
                'result': {'sid_mask': _mask(sid, 18), 'sid_len': len(sid)}}
    sso = _sso_session(saved, url, http=http)
    if action == 'h5':
        return {'ok': bool(sso['jwt']), 'result': {
            'sid_mask': _mask(sso['sid'], 18), 'jwt_len': len(sso['jwt']),
            'has_session_token': bool(sso['session_token']),
            'max_age': sso['max_age']}}
    if action == 'userinfo':
        if not sso['session_token']:
            raise AppLoginError('未取得活动会话，无法查询用户信息。')
        status, _h, body = http('POST', BASE + '/qwhdhub/api/mark/user/info', {
            'Content-Type': 'application/json;charset=UTF-8', 'Accept': '*/*',
            'Origin': BASE, 'login-check': '1',
            'x-requested-with': 'XMLHttpRequest',
            'Cookie': 'QWHD_SESSION_TOKEN=' + sso['session_token'],
        }, b'{}')
        try:
            result = json.loads(body)
        except Exception:
            result = {'body_preview': str(body or '')[:1000]}
        return {'ok': status == 200, 'status': status, 'result': _redact(result)}
    raise AppLoginError('未知操作。')


def app_token_export(unified, login_id=None):
    with unified.lock:
        records = list(unified.records.values())
    if login_id:
        records = [r for r in records if r.id == login_id]
        if not records:
            raise AppLoginError('账号不存在，请刷新列表。')
    return {'exported_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'accounts': [{'phone': r.phone, 'name': r.name,
                          'province_code': str((r.profile or {}).get('provinceCode') or ''),
                          'city_code': str((r.profile or {}).get('cityCode') or ''),
                          'app_token': r.cookie,
                          'xk': str(((r.app_context or {}).get('cmcc12') or {})
                                    .get('identity', {}).get('xk') or '')}
                         for r in records]}


def diag(unified):
    checks = []
    payload = accounts_payload(unified)
    checks.append({'name': '共享账号池', 'ok': True,
                   'detail': f"共 {payload['stats']['total']} 个账号"})
    try:
        pool = device_pool_status()
        checks.append({'name': '设备身份池', 'ok': True,
                       'detail': f"当前 {pool['current'].get('label') or '—'}，"
                                 f"池内 {len(pool['pool'])} 个身份"})
    except Exception as exc:
        checks.append({'name': '设备身份池', 'ok': False, 'detail': str(exc)})
    try:
        import curl_cffi  # noqa: F401
        checks.append({'name': 'curl_cffi', 'ok': True, 'detail': '已安装'})
    except Exception:
        checks.append({'name': 'curl_cffi', 'ok': False, 'detail': '未安装，实网请求不可用'})
    checks.append({'name': '账号存储', 'ok': not unified.load_error,
                   'detail': unified.load_error or '正常'})
    return {'ok': all(c['ok'] for c in checks), 'checks': checks,
            'stats': payload['stats']}


OPENAPI = {
    'openapi': '3.0.0',
    'info': {'title': '移动工作站账号管理 API', 'version': '1.0.0',
             'description': '账号卡片墙 / 导入 / 一键换票 / 执行调用 / 设备身份'},
    'servers': [{'url': '/'}],
    'paths': {
        '/api/tools/accounts': {'get': {'summary': '账号卡片墙（脱敏）+ 统计'}},
        '/api/tools/accounts/import': {'post': {'summary': '新增账号：xk / 加密请求体 / HAR'}},
        '/api/tools/accounts/refresh': {'post': {'summary': '一键换票（单个或全部）'}},
        '/api/tools/accounts/run': {'post': {'summary': '执行活动调用（10086.cn 域）'}},
        '/api/tools/three-network/send': {'post': {'summary': '三网登录发码'}},
        '/api/tools/three-network/login': {'post': {'summary': '三网登录入库'}},
        '/api/tools/app-token-file': {'get': {'summary': '导出 app_token 文件'}},
        '/api/tools/decrypt': {'post': {'summary': '加密请求体解密（脱敏展示）'}},
        '/api/tools/diag': {'get': {'summary': '诊断'}},
        '/api/tools/account/session': {'post': {'summary': 'sid / H5 token / 用户信息'}},
        '/api/device-pool': {'get': {'summary': '设备身份池'}},
        '/api/device-pool/probe': {'post': {'summary': '探测设备身份（实网）'}},
    },
}
