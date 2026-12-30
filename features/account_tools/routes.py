"""账号管理页内工具接口：导入/换票/导出/三网登录/执行调用/
会话信息/解密/诊断，全部收在账号管理一页。

账号数据全部走共享池；响应脱敏（app-token 导出文件除外，该文件即
凭据本身，仅本机访问密码保护下下载）。
"""
from __future__ import annotations

import json
import re
import threading
import time

from flask import Response, jsonify, redirect, request

from workspace.accounts.cmcc12 import tools
from workspace.accounts.cmcc12.adapter import (
    _ensure_configured,
    device_delete,
    device_import_har,
    device_pool_status,
    device_rotate,
    device_synth,
)
from workspace.accounts.login import AppLoginError


def register_account_tools(app, coordinator) -> None:
    unified = coordinator.unified
    three_net_flows = {}  # phone -> (flow, sent_at)
    three_net_lock = threading.Lock()
    probe_state = {'last_at': 0.0}

    @app.get('/account-tools')
    def account_tools_page():
        # 旧入口兼容：功能已收进账号管理页签，跳到执行调用页签。
        return redirect('/accounts?tab=run')

    def fail(exc, status=400):
        return jsonify(error=str(exc), code=getattr(exc, 'code', '')), status

    def body():
        return request.get_json(silent=True) or {}

    def saved_or_404(login_id):
        saved = unified.get_id(login_id)
        if saved is None:
            raise AppLoginError('账号不存在，请刷新列表。')
        return saved

    @app.get('/api/tools/accounts')
    def tools_accounts():
        return jsonify(**tools.accounts_payload(unified))

    @app.post('/api/tools/accounts/import')
    def tools_import():
        # HAR 抓包通常数 MB，全局 64KB 上限会 413；与活动包导入同模式单独放宽。
        request.max_content_length = 32 * 1024 * 1024
        try:
            return jsonify(**tools.import_account(unified, body()))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/tools/accounts/refresh')
    def tools_refresh():
        try:
            return jsonify(**tools.refresh_accounts(unified, body().get('id') or None))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/tools/accounts/run')
    def tools_run():
        data = body()
        try:
            saved = saved_or_404(data.get('id'))
            return jsonify(**tools.run_activity(unified, saved, data.get('act_url') or ''))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/tools/three-network/send')
    def three_network_send():
        from workspace.accounts.cmcc12 import Cmcc12LoginSession
        phone = str(body().get('phone') or '').strip()
        if not re.fullmatch(r'1[3-9][0-9]{9}', phone):
            return jsonify(error='请输入正确的 11 位手机号。'), 400
        now = time.time()
        with three_net_lock:
            for key in [k for k, (_f, at) in three_net_flows.items() if now - at > 600]:
                three_net_flows.pop(key, None)
            prev = three_net_flows.get(phone)
            if prev and now - prev[1] < 60:
                return jsonify(error='验证码发送过于频繁，请约 1 分钟后再试。',
                               retry_after=int(60 - (now - prev[1])) + 1), 429
        flow = Cmcc12LoginSession()
        try:
            status = flow.send_sms(phone)
        except AppLoginError as exc:
            return fail(exc)
        with three_net_lock:
            three_net_flows[phone] = (flow, time.time())
        return jsonify(ok=True, **status)

    @app.post('/api/tools/three-network/login')
    def three_network_login():
        data = body()
        phone = str(data.get('phone') or '').strip()
        code = str(data.get('code') or '').strip()
        with three_net_lock:
            entry = three_net_flows.get(phone)
        flow = entry[0] if entry and time.time() - entry[1] <= 600 else None
        if flow is None:
            return jsonify(error='请先发送验证码。'), 400
        try:
            cookie = flow.login(phone, code)
        except AppLoginError as exc:
            return fail(exc)
        with three_net_lock:
            three_net_flows.pop(phone, None)
        context = flow.export_context()
        context.setdefault('tools', {}).update(source='three-network',
                                               last_action='login',
                                               last_note='三网登录入库')
        existing = unified.get(phone)
        saved = unified.remember(phone, cookie, dict(flow.user_info),
                                 existing.token if existing else '',
                                 str(data.get('name') or '').strip()[:40],
                                 app_context=context)
        coordinator.notify_login_restored(saved.id)
        return jsonify(ok=True, message='三网登录成功，账号已入库',
                       account=tools.account_view(saved))

    @app.post('/api/tools/app-token-file')
    def tools_app_token_file():
        # 导出文件即凭据：POST + CSRF，避免 GET 预取/误点全量泄漏。
        try:
            payload = tools.app_token_export(unified, body().get('id') or None)
        except AppLoginError as exc:
            return fail(exc)
        return Response(json.dumps(payload, ensure_ascii=False, indent=2),
                        mimetype='application/json',
                        headers={'Content-Disposition':
                                 'attachment; filename="app_token.json"',
                                 'Cache-Control': 'no-store'})

    @app.post('/api/tools/decrypt')
    def tools_decrypt():
        try:
            return jsonify(**tools.decrypt_body_view(body().get('body_b64') or ''))
        except AppLoginError as exc:
            return fail(exc)

    @app.get('/api/tools/diag')
    def tools_diag():
        return jsonify(**tools.diag(unified))

    @app.get('/api/tools/openapi.json')
    def tools_openapi():
        return jsonify(tools.OPENAPI)

    @app.get('/tools/docs')
    def tools_docs():
        rows = ''.join(
            f'<tr><td>{method.upper()}</td><td><code>{path}</code></td>'
            f'<td>{spec.get("summary", "")}</td></tr>'
            for path, methods in tools.OPENAPI['paths'].items()
            for method, spec in methods.items())
        return Response(
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<title>账号管理 API 文档</title><style>body{font-family:system-ui;'
            'margin:32px;color:#1f2937}table{border-collapse:collapse}'
            'td{border:1px solid #e5e7eb;padding:6px 12px}</style></head><body>'
            '<h1>账号管理 API 文档</h1><p>OpenAPI JSON：'
            '<a href="/api/tools/openapi.json">/api/tools/openapi.json</a></p>'
            f'<table>{rows}</table></body></html>',
            mimetype='text/html; charset=utf-8')

    @app.post('/api/tools/account/session')
    def tools_account_session():
        data = body()
        try:
            saved = saved_or_404(data.get('id'))
            return jsonify(**tools.account_session(
                saved, str(data.get('action') or ''), data.get('act_url') or ''))
        except AppLoginError as exc:
            return fail(exc)

    # 设备身份池：路由函数名加 _route 后缀，避免与 adapter 导入函数同名遮蔽。
    @app.get('/api/device-pool')
    def device_pool_route():
        try:
            return jsonify(**device_pool_status())
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/device-pool/rotate')
    def device_rotate_route():
        try:
            return jsonify(**device_rotate(str(body().get('kind') or 'rotate')))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/device-pool/synth')
    def device_synth_route():
        try:
            return jsonify(**device_synth(body().get('base_key') or None))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/device-pool/delete')
    def device_delete_route():
        data = body()
        try:
            return jsonify(**device_delete(
                str(data.get('key') or ''), bool(data.get('clear_quota'))))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/device-pool/import')
    def device_import_route():
        # HAR 抓包通常数 MB，与账号导入同模式单独放宽全局上限。
        request.max_content_length = 32 * 1024 * 1024
        data = body()
        try:
            return jsonify(**device_import_har(
                data.get('har_text') or '', bool(data.get('activate', True))))
        except AppLoginError as exc:
            return fail(exc)

    @app.post('/api/device-pool/probe')
    @app.post('/api/cmcc12/device-pool/probe')
    def device_probe():
        from workspace.accounts.cmcc12 import cmcc_app2
        _ensure_configured()
        key = str(body().get('key') or '')
        now = time.time()
        if now - probe_state['last_at'] < 60:
            return jsonify(error='探测过于频繁，请约 1 分钟后再试（探测是真实登录尝试）。'), 429
        with cmcc_app2.POOL_LOCK:
            ident = cmcc_app2.load_identity()
            if key:
                found = None
                for item in cmcc_app2.load_har_identities():
                    if item.get('key') == key:
                        found = item
                        break
                if found is None and key not in cmcc_app2.REGISTERED_IDENTITIES:
                    return jsonify(error='设备身份不存在，请刷新列表。'), 404
                if found is not None:
                    ident = found
                elif key in cmcc_app2.REGISTERED_IDENTITIES:
                    ident = cmcc_app2.build_identity(key)
        probe_state['last_at'] = now
        result = cmcc_app2.probe_identity(ident)
        return jsonify(ok=result.get('verdict') == 'xk_registered', probe=result)
