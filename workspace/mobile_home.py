"""响应式移动端首页：总览/号码/权益与调度/额度/账户。

对标星屿中心并超越：总览紫色账户卡+统计卡+任务网格+最新战果；
权益三 tab（战果收益分类筛选搜索 / 自动任务全自动托管+分类+每任务
开关与执行号码 / 执行日志）；号码页；账户页推送配置与外观切换。

聚合只读本地状态（账号池、功能开关、到账台账、各活动本地记录），
不触发官方查询；开关走既有真实接口：模块启用走 feature_control，
自动执行/执行号码走各活动 scheduler 设置，推送走 notify 设置。
"""
from __future__ import annotations

from datetime import datetime

from flask import jsonify, render_template, request

from activities.activity_common.base import ActivityError
from activities.activity_common.region import account_region
from workspace.notify import SHANGHAI


def _schedulers(app):
    """platform_id -> scheduler for loaded activity modules."""
    platforms = app.extensions.get('platform_manager')
    entries = getattr(platforms, 'platforms', {}) or {}
    result = {}
    for platform_id, entry in entries.items():
        if not isinstance(entry, dict) or entry.get('state') != 'running':
            continue
        scheduler = getattr(entry.get('controller'), 'scheduler', None)
        # Only generic activity schedulers carry spec/settings; bespoke
        # ones (cloud tasks, wechat checkin) keep their own pages.
        if scheduler is not None and isinstance(
                getattr(scheduler, 'data', None), dict) \
                and isinstance(getattr(scheduler, 'spec', None), dict) \
                and hasattr(scheduler, 'update_settings'):
            result[platform_id] = scheduler
    return result


def _category(feature, scheduler):
    if scheduler is None:
        return '核心功能'
    region = (scheduler.spec.get('region') or {}).get('label')
    if region:
        return region
    if feature.get('temporary'):
        return '限时活动'
    if scheduler.spec.get('period') == 'week':
        return '每周任务'
    return '日常任务'


def _enrich_features(app, features):
    schedulers = _schedulers(app)
    rows = []
    for feature in features:
        scheduler = schedulers.get(feature['id'])
        row = dict(feature)
        row['category'] = _category(feature, scheduler)
        if scheduler is None:
            row['auto'] = None
            row['account_selection'] = []
            row['region_label'] = ''
        else:
            settings = scheduler.data.get('settings') or {}
            row['auto'] = {
                'enabled': bool(settings.get('enabled')),
                'start_time': settings.get('start_time', ''),
            }
            row['account_selection'] = list(
                scheduler.data.get('account_selection') or [])
            row['region_label'] = (
                scheduler.spec.get('region') or {}).get('label', '')
        rows.append(row)
    return rows


def _recent_logs(app, limit=100):
    """汇总各活动本地执行记录（只读），形状不符的条目直接跳过。"""
    logs = []
    titles = {}
    platforms = app.extensions.get('platform_manager')
    entries = getattr(platforms, 'platforms', {}) or {}
    for platform_id, entry in entries.items():
        if isinstance(entry, dict):
            titles[platform_id] = entry.get('title') or platform_id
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
                for row in rows[-8:]:
                    if isinstance(row, dict) and row.get('at'):
                        logs.append({
                            'at': str(row['at']),
                            'source': platform_id,
                            'source_title': titles[platform_id],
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
                        'source_title': titles[platform_id],
                        'state': 'guess',
                        'message': str(row.get('text') or '')[:200],
                    })
    logs.sort(key=lambda row: row['at'], reverse=True)
    return logs[:limit]


def _set_auto(scheduler, enabled):
    settings = dict(scheduler.data.get('settings') or {})
    if bool(settings.get('enabled')) == enabled:
        return False
    settings['enabled'] = enabled
    scheduler.update_settings(settings)
    return True


def register_mobile_home(app):
    @app.get('/mobile')
    def mobile_home():
        return render_template('mobile_home.html')

    @app.get('/api/mobile/overview')
    def mobile_overview():
        unified = app.extensions.get('unified_logins')
        accounts = unified.public() if unified is not None else []
        for account in accounts:
            account['region_name'] = account_region(account)['name']
        features_control = app.extensions.get('feature_control')
        features = _enrich_features(
            app, features_control.public() if features_control else [])
        ledger = app.extensions.get('ledger')
        summary = ledger.summary() if ledger is not None else {
            'month': datetime.now(SHANGHAI).strftime('%Y-%m'),
            'count': 0, 'by_category': {}, 'by_account': {}, 'entries': [],
        }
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
        auto_rows = [f for f in features if f.get('auto') is not None]
        notify = app.extensions.get('notify')
        return jsonify(
            server_time=datetime.now(SHANGHAI).isoformat(timespec='seconds'),
            stats={
                'accounts_total': len(accounts),
                'accounts_active': sum(1 for a in accounts if a.get('logged_in')),
                'accounts_login_required': sum(
                    1 for a in accounts if a.get('status') == 'login_required'),
                'features_total': len(features),
                'features_enabled': sum(1 for f in features if f.get('enabled')),
                'auto_total': len(auto_rows),
                'auto_enabled': sum(
                    1 for f in auto_rows if f['auto']['enabled']),
                'ledger_month_count': summary.get('count', 0),
                'ledger_today_count': sum(
                    1 for e in entries if str(e.get('at') or '').startswith(today)),
            },
            accounts=accounts,
            features=features,
            categories=sorted({f['category'] for f in features}),
            ledger=summary,
            logs=_recent_logs(app),
            notify=notify.public_status() if notify is not None else None,
        )

    @app.post('/api/mobile/features/<feature_id>/auto')
    def mobile_feature_auto(feature_id):
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or type(payload.get('enabled')) is not bool:
            return jsonify(error='请提供自动执行开关状态。'), 400
        scheduler = _schedulers(app).get(feature_id)
        if scheduler is None:
            return jsonify(error='该模块没有自动任务调度，请在其功能页设置。'), 409
        try:
            _set_auto(scheduler, payload['enabled'])
        except ActivityError as error:
            return jsonify(error=str(error), code=error.code), error.status
        return jsonify(
            message=scheduler.spec['title'] + (
                '自动执行已开启。' if payload['enabled'] else '自动执行已关闭。'),
            auto={'enabled': payload['enabled'],
                  'start_time': (scheduler.data.get('settings') or {}).get(
                      'start_time', '')})

    @app.post('/api/mobile/auto-hosting')
    def mobile_auto_hosting():
        """全自动托管总开关：批量开关各活动自动执行（真实 scheduler 设置）。

        开启时只覆盖模块已启用的活动，不擅自启用已关闭模块；关闭时
        关闭全部活动自动执行。核心功能（签到/星动日等）有各自调度，
        不在此批量范围内，页面上明示。
        """
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or type(payload.get('enabled')) is not bool:
            return jsonify(error='请提供全自动托管开关状态。'), 400
        enabled = payload['enabled']
        features_control = app.extensions.get('feature_control')
        changed, skipped, failed = 0, 0, []
        for feature_id, scheduler in _schedulers(app).items():
            if enabled and features_control is not None \
                    and not features_control.enabled(feature_id):
                skipped += 1
                continue
            try:
                if _set_auto(scheduler, enabled):
                    changed += 1
            except ActivityError as error:
                failed.append(scheduler.spec['title'] + '：' + str(error))
        message = ('全自动托管已开启' if enabled else '全自动托管已关闭') \
            + f'，变更 {changed} 个活动'
        if skipped:
            message += f'，跳过 {skipped} 个已关闭模块'
        if failed:
            message += '；失败：' + '；'.join(failed[:3])
        return jsonify(message=message + '。', changed=changed,
                       skipped=skipped, failed=failed)

    return app
