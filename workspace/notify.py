"""External push notifications (Bark / Server酱 / PushPlus / generic Webhook).

Secrets come only from environment variables (or a local ``.env`` file read at
startup); the web panel shows masked status and non-secret switches, never the
keys themselves.  Delivery is best-effort and deduplicated: the same event key
inside its window is sent once, failures of the same kind merge into one
notice, and a daily report summarises recorded events at most once per
20 hours unless forced from the panel.

Environment variables (see ``.env.example``):
    LINGXI_NOTIFY_ENABLED=1
    LINGXI_NOTIFY_BARK_KEY / LINGXI_NOTIFY_BARK_SERVER (default api.day.app)
    LINGXI_NOTIFY_SERVERCHAN_SENDKEY
    LINGXI_NOTIFY_PUSHPLUS_TOKEN
    LINGXI_NOTIFY_WEBHOOK_URL / LINGXI_NOTIFY_WEBHOOK_KIND
        (auto|generic|wecom|dingtalk|feishu; auto detects by host)
    LINGXI_NOTIFY_REPORT_TIME=21:30   daily report clock (Asia/Shanghai)
    LINGXI_NOTIFY_ALLOW_PRIVATE=1     allow LAN webhook targets (default off)
    LINGXI_ENV_FILE=/path/.env        explicit .env location
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

SHANGHAI = timezone(timedelta(hours=8))
REPORT_DEDUPE_HOURS = 20
FAILURE_DEDUPE_HOURS = 12
MAX_EVENTS_KEPT = 400


def load_dotenv(path=None, environ=None):
    """Fill missing env vars from a .env file; real environment wins."""
    environ = os.environ if environ is None else environ
    candidates = []
    if path or environ.get('LINGXI_ENV_FILE'):
        candidates.append(Path(path or environ['LINGXI_ENV_FILE']))
    else:
        candidates.append(Path(__file__).resolve().parent.parent / '.env')
    loaded = {}
    for candidate in candidates:
        try:
            lines = candidate.read_text(encoding='utf-8').splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, value = line.partition('=')
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in environ:
                environ[key] = value
                loaded[key] = value
    return loaded


def _truthy(value, default=False):
    if value is None or value == '':
        return default
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def mask_phone(value):
    text = str(value or '')
    return text[:3] + '****' + text[-4:] if re.fullmatch(r'1\d{10}', text) else text


def _host_is_private(host):
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return True  # unresolvable custom target: refuse rather than guess
    return any(not ipaddress.ip_address(info[4][0]).is_global for info in infos)


def validate_push_url(url, *, allow_private=False):
    """SSRF guard for user-configured push targets."""
    parts = urlsplit(str(url or ''))
    if parts.scheme not in ('https', 'http') or not parts.hostname:
        raise ValueError('推送地址必须是完整的 http(s) URL。')
    if parts.scheme == 'http' and not allow_private:
        raise ValueError('自定义推送地址须使用 https；局域网 http 需设置 LINGXI_NOTIFY_ALLOW_PRIVATE=1。')
    if not allow_private and _host_is_private(parts.hostname):
        raise ValueError('推送地址指向内网/本机，已拦截；确需局域网推送请设置 LINGXI_NOTIFY_ALLOW_PRIVATE=1。')
    return url


class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_private):
        self.allow_private = allow_private

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_push_url(newurl, allow_private=self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _urllib_post(url, *, json_body=None, form=None, allow_private=False, timeout=15):
    validate_push_url(url, allow_private=allow_private)
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode()
        content_type = 'application/json; charset=utf-8'
    else:
        from urllib.parse import urlencode
        data = urlencode(form or {}).encode()
        content_type = 'application/x-www-form-urlencoded'
    request = urllib.request.Request(
        url, data=data, method='POST',
        headers={'Content-Type': content_type, 'User-Agent': 'cmcc-workspace-notify/1'})
    opener = urllib.request.build_opener(_GuardedRedirect(allow_private))
    with opener.open(request, timeout=timeout) as response:
        return response.status, response.read(4096).decode('utf-8', 'replace')


def webhook_payload(kind, url, title, body):
    if kind == 'auto':
        host = urlsplit(url).hostname or ''
        kind = ('wecom' if host.endswith('qyapi.weixin.qq.com')
                else 'dingtalk' if host.endswith('oapi.dingtalk.com')
                else 'feishu' if host.endswith('open.feishu.cn') or host.endswith('open.larksuite.com')
                else 'generic')
    text = f'{title}\n\n{body}' if body else title
    if kind == 'wecom':
        return {'msgtype': 'markdown', 'markdown': {'content': f'**{title}**\n{body}'}}
    if kind == 'dingtalk':
        return {'msgtype': 'markdown', 'markdown': {'title': title, 'text': f'### {title}\n\n{body}'}}
    if kind == 'feishu':
        return {'msg_type': 'text', 'content': {'text': text}}
    return {'title': title, 'content': body, 'text': text, 'source': 'cmcc_workspace'}


class NotifyService:
    def __init__(self, storage=None, environ=None, poster=None, now=None):
        self.storage = storage
        self.environ = os.environ if environ is None else environ
        self.poster = poster or _urllib_post
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.lock = threading.RLock()
        self._thread = None
        self._stop = threading.Event()
        self.state = {'sent': {}, 'events': [], 'last_report_at': '', 'last_result': ''}
        if storage is not None:
            try:
                saved = storage.load_activity_data('notify-state')
            except Exception:
                saved = None
            if isinstance(saved, dict):
                self.state.update({k: saved[k] for k in self.state if k in saved})
        self.settings = {'enabled': None, 'report_enabled': True, 'report_time': ''}
        if storage is not None:
            try:
                saved = storage.load_activity_data('notify-settings')
            except Exception:
                saved = None
            if isinstance(saved, dict):
                self.settings.update({k: saved[k] for k in self.settings if k in saved})

    # -- configuration -----------------------------------------------------
    def _env(self, name):
        return str(self.environ.get(name) or '').strip()

    def channels(self):
        result = []
        if self._env('LINGXI_NOTIFY_BARK_KEY'):
            result.append('bark')
        if self._env('LINGXI_NOTIFY_SERVERCHAN_SENDKEY'):
            result.append('serverchan')
        if self._env('LINGXI_NOTIFY_PUSHPLUS_TOKEN'):
            result.append('pushplus')
        if self._env('LINGXI_NOTIFY_WEBHOOK_URL'):
            result.append('webhook')
        return result

    def enabled(self):
        if self.settings.get('enabled') is not None:
            return bool(self.settings['enabled']) and bool(self.channels())
        return _truthy(self._env('LINGXI_NOTIFY_ENABLED'), default=bool(self.channels())) \
            and bool(self.channels())

    def report_time(self):
        value = self.settings.get('report_time') or self._env('LINGXI_NOTIFY_REPORT_TIME') or '21:30'
        return value if re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', str(value)) else '21:30'

    def public_status(self):
        def masked(name):
            value = self._env(name)
            return {'configured': bool(value),
                    'hint': (value[:2] + '…' + value[-2:]) if len(value) > 6 else ('已配置' if value else '')}
        webhook = self._env('LINGXI_NOTIFY_WEBHOOK_URL')
        return {
            'enabled': self.enabled(),
            'channels': self.channels(),
            'bark': masked('LINGXI_NOTIFY_BARK_KEY'),
            'bark_server': self._env('LINGXI_NOTIFY_BARK_SERVER') or 'https://api.day.app',
            'serverchan': masked('LINGXI_NOTIFY_SERVERCHAN_SENDKEY'),
            'pushplus': masked('LINGXI_NOTIFY_PUSHPLUS_TOKEN'),
            'webhook': {'configured': bool(webhook),
                        'host': urlsplit(webhook).hostname or '' if webhook else '',
                        'kind': self._env('LINGXI_NOTIFY_WEBHOOK_KIND') or 'auto'},
            'report_enabled': bool(self.settings.get('report_enabled', True)),
            'report_time': self.report_time(),
            'last_report_at': self.state.get('last_report_at', ''),
            'last_result': self.state.get('last_result', ''),
            'events_today': sum(1 for e in self.state['events']
                                 if e.get('date') == self.now().date().isoformat()),
            'config_hint': '密钥只从环境变量/.env 读取（见 .env.example），面板不保存密钥；'
                           '修改 .env 后重启工具台生效。',
        }

    def update_settings(self, payload):
        if not isinstance(payload, dict):
            raise ValueError('请提供有效的推送设置。')
        updated = dict(self.settings)
        if 'enabled' in payload:
            if not isinstance(payload['enabled'], bool):
                raise ValueError('推送开关必须是布尔值。')
            updated['enabled'] = payload['enabled']
        if 'report_enabled' in payload:
            if not isinstance(payload['report_enabled'], bool):
                raise ValueError('战报开关必须是布尔值。')
            updated['report_enabled'] = payload['report_enabled']
        if 'report_time' in payload:
            value = str(payload['report_time'] or '')
            if value and not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
                raise ValueError('战报时间请用 HH:MM 格式。')
            updated['report_time'] = value
        with self.lock:
            if self.storage is not None:
                self.storage.save_activity_data('notify-settings', updated)
            self.settings = updated
        return self.public_status()

    def _save_state(self):
        if self.storage is not None:
            try:
                self.storage.save_activity_data('notify-state', self.state)
            except Exception:
                pass  # push bookkeeping must never break the business flow

    # -- sending -----------------------------------------------------------
    def _deliver(self, title, body):
        allow_private = _truthy(self._env('LINGXI_NOTIFY_ALLOW_PRIVATE'))
        results = {}
        bark_key = self._env('LINGXI_NOTIFY_BARK_KEY')
        if bark_key:
            server = (self._env('LINGXI_NOTIFY_BARK_SERVER') or 'https://api.day.app').rstrip('/')
            results['bark'] = self.poster(
                f'{server}/{bark_key}',
                json_body={'title': title, 'body': body, 'group': 'cmcc_workspace'},
                allow_private=allow_private)
        sendkey = self._env('LINGXI_NOTIFY_SERVERCHAN_SENDKEY')
        if sendkey:
            results['serverchan'] = self.poster(
                f'https://sctapi.ftqq.com/{sendkey}.send',
                form={'title': title, 'desp': body}, allow_private=False)
        token = self._env('LINGXI_NOTIFY_PUSHPLUS_TOKEN')
        if token:
            results['pushplus'] = self.poster(
                'https://www.pushplus.plus/send',
                json_body={'token': token, 'title': title, 'content': body,
                           'template': 'markdown'},
                allow_private=False)
        webhook = self._env('LINGXI_NOTIFY_WEBHOOK_URL')
        if webhook:
            kind = self._env('LINGXI_NOTIFY_WEBHOOK_KIND') or 'auto'
            results['webhook'] = self.poster(
                webhook, json_body=webhook_payload(kind, webhook, title, body),
                allow_private=allow_private)
        return results

    def send(self, title, body='', *, event_key=None, dedupe_hours=None, force=False):
        """Send once per event key inside its dedupe window.

        Returns {'sent': bool, 'reason': str, 'channels': {...}}; never raises
        for delivery problems so callers can fire-and-forget.
        """
        title, body = str(title)[:120], str(body)[:4000]
        if not force and not self.enabled():
            return {'sent': False, 'reason': 'disabled', 'channels': {}}
        if not self.channels():
            return {'sent': False, 'reason': 'no_channel', 'channels': {}}
        key = hashlib.sha256(str(event_key or f'{title}\n{body}').encode()).hexdigest()
        window = FAILURE_DEDUPE_HOURS if dedupe_hours is None else dedupe_hours
        now = self.now()
        with self.lock:
            last = self.state['sent'].get(key)
            if not force and last and window > 0:
                try:
                    if now - datetime.fromisoformat(last['at']) < timedelta(hours=window):
                        last['suppressed'] = int(last.get('suppressed', 0)) + 1
                        self._save_state()
                        return {'sent': False, 'reason': 'deduped',
                                'suppressed': last['suppressed'], 'channels': {}}
                except ValueError:
                    pass
            try:
                results = self._deliver(title, body)
                ok = {name: status for name, (status, _text) in results.items()}
                failed = [name for name, status in ok.items() if not 200 <= status < 300]
                result = {'sent': not failed, 'reason': 'ok' if not failed else 'channel_failed',
                          'channels': ok}
            except Exception as error:  # network / SSRF guard / bad URL
                result = {'sent': False, 'reason': 'error', 'error': str(error)[:200],
                          'channels': {}}
            self.state['sent'][key] = {'at': now.isoformat(), 'title': title,
                                       'suppressed': 0, 'ok': result['sent']}
            # keep the dedupe ledger bounded
            if len(self.state['sent']) > 500:
                for old in sorted(self.state['sent'],
                                  key=lambda k: self.state['sent'][k]['at'])[:100]:
                    del self.state['sent'][old]
            self.state['last_result'] = (
                f"{now:%m-%d %H:%M} {title}：{'已发送' if result['sent'] else result['reason']}")
            self._save_state()
            return result

    def notify_failure(self, account_label, category, message):
        """Merged failure notice: same account+category at most once/12h."""
        label = mask_phone(account_label)
        return self.send(f'⚠️ {category}失败', f'账号 {label}\n{message}',
                         event_key=f'failure:{label}:{category}',
                         dedupe_hours=FAILURE_DEDUPE_HOURS)

    # -- daily report --------------------------------------------------------
    def record_event(self, account_label, category, summary, *, ok=True):
        now = self.now()
        with self.lock:
            self.state['events'].append({
                'date': now.date().isoformat(), 'at': now.isoformat(),
                'account': mask_phone(account_label), 'category': str(category),
                'summary': str(summary)[:300], 'ok': bool(ok)})
            self.state['events'] = self.state['events'][-MAX_EVENTS_KEPT:]
            self._save_state()

    def build_report(self, day=None):
        day = day or self.now().date().isoformat()
        events = [e for e in self.state['events'] if e.get('date') == day]
        if not events:
            return f'今日战报（{day}）', '今天还没有记录到任务结果。'
        lines = []
        for account in sorted({e['account'] for e in events}):
            rows = [e for e in events if e['account'] == account]
            lines.append(f'【{account}】成功 {sum(e["ok"] for e in rows)} · '
                         f'失败 {sum(not e["ok"] for e in rows)}')
            lines.extend(f"  {'✅' if e['ok'] else '❌'} {e['category']}：{e['summary']}"
                         for e in rows)
        return f'今日战报（{day}）', '\n'.join(lines)

    def send_daily_report(self, *, force=False):
        now = self.now()
        if not force:
            if not self.settings.get('report_enabled', True) or not self.enabled():
                return {'sent': False, 'reason': 'disabled'}
            last = self.state.get('last_report_at') or ''
            if last:
                try:
                    if now - datetime.fromisoformat(last) < timedelta(hours=REPORT_DEDUPE_HOURS):
                        return {'sent': False, 'reason': 'deduped'}
                except ValueError:
                    pass
        title, body = self.build_report()
        result = self.send(title, body, event_key=f'report:{now.date().isoformat()}',
                           dedupe_hours=REPORT_DEDUPE_HOURS, force=force)
        if result['sent']:
            with self.lock:
                self.state['last_report_at'] = now.isoformat()
                self._save_state()
        return result

    # -- background tick -----------------------------------------------------
    def tick(self):
        now = self.now()
        hour, minute = map(int, self.report_time().split(':'))
        if now >= now.replace(hour=hour, minute=minute, second=0, microsecond=0):
            self.send_daily_report()

    def start(self):
        if self._thread is not None:
            return
        self._stop.clear()

        def run():
            while not self._stop.wait(60):
                try:
                    self.tick()
                except Exception:
                    pass
        self._thread = threading.Thread(target=run, name='notify', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread = None


def register_notify(app, database):
    from flask import jsonify, request
    load_dotenv()
    service = NotifyService(storage=database)
    app.extensions['notify'] = service

    @app.get('/api/notify/status')
    def notify_status():
        return jsonify(service.public_status())

    @app.post('/api/notify/settings')
    def notify_settings():
        try:
            return jsonify(service.update_settings(request.get_json(silent=True)))
        except ValueError as error:
            return jsonify(error=str(error)), 400

    @app.post('/api/notify/test')
    def notify_test():
        result = service.send('cmcc_workspace 推送测试',
                              '看到这条说明推送渠道配置正确。',
                              event_key=f'test:{int(time.time())}', force=True)
        status = 200 if result['sent'] else 502
        return jsonify(result, status=service.public_status()), status

    @app.post('/api/notify/report')
    def notify_report():
        result = service.send_daily_report(force=True)
        status = 200 if result['sent'] else 502
        return jsonify(result), status

    return service
