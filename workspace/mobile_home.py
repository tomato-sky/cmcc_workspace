"""响应式移动端首页：总览/号码/权益/额度/账户底栏 + 任务卡片/日志/收益。

只读聚合现有本地状态（账号池、功能开关、到账台账、各活动本地记录），
不触发任何官方查询；官方余额/卡券仍在对应功能页按需查询。
"""
from __future__ import annotations

from datetime import datetime

from flask import jsonify, render_template

from workspace.notify import SHANGHAI


def _recent_logs(app, limit=50):
    """汇总各活动本地执行记录（只读），形状不符的条目直接跳过。"""
    logs = []
    platforms = app.extensions.get('platform_manager')
    entries = getattr(platforms, 'platforms', {}) or {}
    for platform_id, entry in entries.items():
        controller = entry.get('controller') if isinstance(entry, dict) else None
        scheduler = getattr(controller, 'scheduler', None)
        data = getattr(scheduler, 'data', None)
        if not isinstance(data, dict):
            continue
        records = data.get('records')
        if isinstance(records, dict):
            for rows in records.values():
                if not isinstance(rows, list):
                    continue
                for row in rows[:5]:
                    if isinstance(row, dict) and row.get('at'):
                        logs.append({
                            'at': str(row['at']),
                            'source': platform_id,
                            'state': str(row.get('state') or ''),
                            'message': str(row.get('message') or '')[:200],
                        })
        guess = getattr(controller, 'guess', None)
        guess_data = getattr(guess, 'data', None)
        if isinstance(guess_data, dict) and isinstance(guess_data.get('log'), list):
            for row in guess_data['log'][:10]:
                if isinstance(row, dict) and row.get('at'):
                    logs.append({
                        'at': str(row['at']),
                        'source': platform_id,
                        'state': 'guess',
                        'message': str(row.get('text') or '')[:200],
                    })
    logs.sort(key=lambda row: row['at'], reverse=True)
    return logs[:limit]


def register_mobile_home(app):
    @app.get('/mobile')
    def mobile_home():
        return render_template('mobile_home.html')

    @app.get('/api/mobile/overview')
    def mobile_overview():
        unified = app.extensions.get('unified_logins')
        accounts = unified.public() if unified is not None else []
        features_control = app.extensions.get('feature_control')
        features = features_control.public() if features_control is not None else []
        ledger = app.extensions.get('ledger')
        summary = ledger.summary() if ledger is not None else {
            'month': datetime.now(SHANGHAI).strftime('%Y-%m'),
            'count': 0, 'by_category': {}, 'by_account': {}, 'entries': [],
        }
        # 台账 account 存的是 login_id，展示前映射为脱敏号码
        labels = {a.get('id'): a.get('phone_masked') for a in accounts}
        for entry in summary.get('entries') or []:
            if entry.get('account') in labels:
                entry['account'] = labels[entry['account']]
        if isinstance(summary.get('by_account'), dict):
            summary['by_account'] = {
                labels.get(key, key): value
                for key, value in summary['by_account'].items()}
        today = datetime.now(SHANGHAI).date().isoformat()
        entries = summary.get('entries') or []
        return jsonify(
            server_time=datetime.now(SHANGHAI).isoformat(timespec='seconds'),
            stats={
                'accounts_total': len(accounts),
                'accounts_active': sum(1 for a in accounts if a.get('logged_in')),
                'accounts_login_required': sum(
                    1 for a in accounts if a.get('status') == 'login_required'),
                'features_total': len(features),
                'features_enabled': sum(1 for f in features if f.get('enabled')),
                'ledger_month_count': summary.get('count', 0),
                'ledger_today_count': sum(
                    1 for e in entries if str(e.get('at') or '').startswith(today)),
            },
            accounts=accounts,
            features=features,
            ledger=summary,
            logs=_recent_logs(app),
        )
    return app
