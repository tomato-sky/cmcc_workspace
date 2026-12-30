"""跨活动到账台账 (award ledger).

One append-only流水 for every confirmed award, recorded at claim time by the
owning module (AI豆领取/兑换、领券中心， later activities call ``record``).
Entries are deduplicated per account+source+name+minute, classified into
话费券/流量月包/流量券/流量日包/AI豆/其他， and paid or threshold coupons are
kept for visibility but excluded from the 到手 totals.  History before this
module shipped cannot be backfilled; recording starts at deployment.
"""
from __future__ import annotations

import re
import threading
from datetime import datetime
from decimal import Decimal, InvalidOperation

from workspace.notify import SHANGHAI, mask_phone

MAX_ENTRIES = 3000
CATEGORY_LABELS = {
    'phone_coupon': '话费券',
    'flow_month': '流量月包',
    'flow_coupon': '流量券',
    'flow_day': '流量日包',
    'beans': 'AI豆',
    'voucher': '领券中心券',
    'other': '其他',
}


def classify_award(name, category=''):
    if category in CATEGORY_LABELS:
        return category
    text = str(name or '')
    if 'AI豆' in text or 'AI 豆' in text:
        return 'beans'
    if '话费' in text:
        return 'phone_coupon'
    if '流量' in text:
        if '日包' in text or '日流量' in text:
            return 'flow_day'
        if '月包' in text:
            return 'flow_month'
        return 'flow_coupon'
    return 'other'


def _amount_text(value):
    if value is None or value == '':
        return ''
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return ''
    return format(amount.normalize(), 'f') if amount.is_finite() else ''


class LedgerService:
    def __init__(self, storage=None, now=None):
        self.storage = storage
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.lock = threading.RLock()
        self.entries = []
        if storage is not None:
            try:
                saved = storage.load_activity_data('award-ledger')
            except Exception:
                saved = None
            if isinstance(saved, dict) and isinstance(saved.get('entries'), list):
                self.entries = saved['entries'][-MAX_ENTRIES:]

    def _save(self):
        if self.storage is not None:
            try:
                self.storage.save_activity_data('award-ledger', {'entries': self.entries})
            except Exception:
                pass  # ledger bookkeeping must never break the claim flow

    def record(self, account, source, name, *, amount=None, unit='',
               category='', paid=False, at=None):
        """Record one confirmed award. Returns the entry, or None if deduped."""
        moment = at or self.now()
        entry = {
            'at': moment.isoformat(),
            'date': moment.date().isoformat(),
            'month': moment.strftime('%Y-%m'),
            'account': mask_phone(account),
            'source': str(source),
            'name': str(name)[:120],
            'amount': _amount_text(amount),
            'unit': str(unit or ''),
            'category': classify_award(name, category),
            'counted': not paid,
        }
        minute = entry['at'][:16]
        with self.lock:
            for old in reversed(self.entries[-50:]):
                if (old['at'][:16] == minute and old['account'] == entry['account']
                        and old['source'] == entry['source']
                        and old['name'] == entry['name']):
                    return None
            self.entries.append(entry)
            self.entries = self.entries[-MAX_ENTRIES:]
            self._save()
        return entry

    def summary(self, month=None, account=None):
        month = month or self.now().strftime('%Y-%m')
        if not re.fullmatch(r'\d{4}-\d{2}', str(month)):
            raise ValueError('月份请用 YYYY-MM 格式。')
        rows = [e for e in self.entries if e['month'] == month
                and (not account or e['account'] == mask_phone(account))]
        by_category, by_account = {}, {}
        for entry in rows:
            for bucket, key in ((by_category, entry['category']),
                                (by_account, entry['account'])):
                slot = bucket.setdefault(key, {'count': 0, 'totals': {}})
                slot['count'] += 1
                if entry['counted'] and entry['amount']:
                    unit = entry['unit'] or '个'
                    total = Decimal(slot['totals'].get(unit, '0')) + Decimal(entry['amount'])
                    slot['totals'][unit] = format(total.normalize(), 'f')
        return {
            'month': month,
            'count': len(rows),
            'by_category': {key: {**value, 'label': CATEGORY_LABELS.get(key, key)}
                            for key, value in sorted(by_category.items())},
            'by_account': by_account,
            'entries': list(reversed(rows[-200:])),
            'note': '台账从上线日起记录，历史到账无法回补；付费/有门槛券不计入到手合计。',
        }


def register_ledger(app, database):
    from flask import jsonify, request
    service = LedgerService(storage=database)
    app.extensions['ledger'] = service

    @app.get('/api/ledger')
    def ledger_summary():
        try:
            return jsonify(service.summary(month=request.args.get('month') or None,
                                           account=request.args.get('account') or None))
        except ValueError as error:
            return jsonify(error=str(error)), 400

    return service
