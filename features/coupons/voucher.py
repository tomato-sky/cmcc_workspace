"""领券中心 (voucher centre) free-coupon scan and claim.

Protocol re-implemented from the public touch.10086.cn appsso2 envelope that
the local wallet already speaks (see client.py): initMessage establishes the
jsessionid-cmcc session, then couponQry lists the claimable pool and
couponReceive claims one batch.  Packets are double-base64 AES-CBC with the
fixed appsso2 key, exactly like the wallet's non-GCM payloads.  The local
account pool supplies the UID, so no captured HAR/token import is needed.

Safety rules (stricter than a plain script):
- only free, no-threshold coupons are claimed; paid-order packs
  (e.g. 通用流量业务券) and recharge/assist/open-business threshold coupons
  are classified and skipped, never claimed;
- already-claimed (userObtainNum > 0), not-yet-open and expired batches are
  skipped;
- a pending marker is persisted before each claim submission; an uncertain
  result is verified by re-querying the pool, never by replaying the claim.
"""
from __future__ import annotations

import base64
import json
import secrets
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from threading import RLock

from recharge.cmcc import SHANGHAI
from workspace.http_transport import requests

from ._common import CouponError
from .client import ORIGIN, CouponClient, _cbc_decrypt, _cbc_encrypt, _unpack

VOUCHER_ENTRY = ORIGIN + '/i/mobile/vouchercent.html'
QUERY_PATH = '/i/v1/cust/couponQry/'
RECEIVE_PATH = '/i/v1/cust/couponReceive/'
ALREADY_CLAIMED_CODE = '060209'

# Words that mark a coupon as costing money to use/obtain.
PAID_WORDS = ('业务券', '元购', '订购', '付费', '购买')
# Words that mark a threshold (recharge / open business / invite) coupon.
THRESHOLD_WORDS = ('充值', '首充', '续费', '开通', '办理', '助力', '邀请', '满')


def encode_packet(value):
    """Double-base64 AES-CBC packet used by couponQry/couponReceive."""
    raw = value if isinstance(value, str) else json.dumps(
        value, ensure_ascii=False, separators=(',', ':'))
    return base64.b64encode(_cbc_encrypt(raw).encode()).decode()


def decode_packet(value):
    return _cbc_decrypt(base64.b64decode(value))


def _msg_id():
    return encode_packet(f'{int(time.time() * 1000)}{secrets.token_hex(6)}')


def classify(row):
    """Return 'free' | 'paid' | 'threshold' for one pool row."""
    text = f"{row.get('name', '')} {row.get('info', '')}"
    if any(word in text for word in PAID_WORDS):
        return 'paid'
    # 无门槛 must not trip the 满/门槛-style checks.
    cleaned = text.replace('无门槛', '')
    if any(word in cleaned for word in THRESHOLD_WORDS):
        return 'threshold'
    return 'free'


def _row(item):
    return {
        'batch_id': str(item.get('batchID') or ''),
        'name': str(item.get('cardName') or '未命名券'),
        'info': str(item.get('cardInfo') or ''),
        'value': str(item.get('couponValue') or ''),
        'unit': str(item.get('unitName') or ''),
        'obtain_from': str(item.get('obtainEffTime') or ''),
        'obtain_until': str(item.get('obtainExpTime') or ''),
        'obtained': int(item.get('userObtainNum') or 0)
        if str(item.get('userObtainNum') or '0').isdigit() else 0,
    }


def claimable(rows, now=None):
    """Free, open, unclaimed rows only."""
    stamp = (now or datetime.now(SHANGHAI)).strftime('%Y%m%d%H%M%S')
    result = []
    for row in rows:
        if not row['batch_id'] or row['obtained'] > 0:
            continue
        if classify(row) != 'free':
            continue
        if row['obtain_from'] and row['obtain_from'] > stamp:
            continue
        if row['obtain_until'] and row['obtain_until'] < stamp:
            continue
        result.append(row)
    return result


class VoucherCenter:
    def __init__(self, credentials, *, storage=None, credential_cache=None,
                 app_session_recover=None, notify=None, ledger=None,
                 client_factory=None):
        self.credentials = credentials
        self.storage = storage
        self.credential_cache = credential_cache
        self.app_session_recover = app_session_recover
        self.notify = notify
        self.ledger = ledger
        self.client_factory = client_factory
        self.lock = RLock()

    def _client(self, login_id):
        if self.client_factory is not None:
            return self.client_factory(login_id)
        return CouponClient(
            lambda: self.credentials(login_id), entry=VOUCHER_ENTRY,
            credential_cache=self.credential_cache,
            app_session_recover=(lambda snapshot: self.app_session_recover(login_id, snapshot))
            if self.app_session_recover else None)

    def _post(self, http, path, body, current):
        current()
        try:
            response = http.post(
                ORIGIN + path,
                json={'inParam': encode_packet(body), 'msgId': _msg_id()},
                headers={'Referer': VOUCHER_ENTRY, 'X-Requested-With': 'XMLHttpRequest',
                         'Content-Type': 'application/json; charset=utf-8'},
                timeout=(10, 25), allow_redirects=False)
        except requests.RequestsError as error:
            raise CouponError('连接领券中心失败，请稍后重试。', 'UPSTREAM_NETWORK') from error
        if response.status_code != 200:
            raise CouponError(f'领券中心 HTTP {response.status_code}', 'UPSTREAM_HTTP')
        value = response.json()
        if not isinstance(value, dict):
            raise CouponError('领券中心响应格式异常。', 'UPSTREAM_FORMAT')
        return value

    def _query_pool(self, http, identity, current):
        body = {'busiType': 'jx', 'areaCode': identity.get('province') or '',
                'channelId': '11', 'obtainBusi': 'lqzx', 'recommendChannel': '11'}
        path = QUERY_PATH + encode_packet(identity['number'])
        data = _unpack(self._post(http, path, body, current))
        rows = []
        for group in data.get('busiData') or []:
            rows.extend(_row(item) for item in group.get('batchInfo') or [])
        return rows

    def probe(self, login_id):
        """Read-only pool scan: what could be claimed, what is skipped why."""
        client = self._client(login_id)
        with client._session() as (http, identity, current):
            rows = self._query_pool(http, identity, current)
        ready = claimable(rows)
        ready_ids = {row['batch_id'] for row in ready}
        annotated = []
        for row in rows:
            kind = classify(row)
            state = ('ready' if row['batch_id'] in ready_ids
                     else 'claimed' if row['obtained'] > 0
                     else 'paid' if kind == 'paid'
                     else 'threshold' if kind == 'threshold'
                     else 'unavailable')
            annotated.append({**row, 'kind': kind, 'state': state,
                              'amount': f"{row['value']}{row['unit']}" if row['value'] else ''})
        return {'total': len(rows), 'ready': len(ready), 'items': annotated,
                'checked_at': datetime.now(SHANGHAI).isoformat()}

    def _pending_key(self, login_id):
        return f'voucher-center-pending:{login_id}'

    def claim(self, login_id, batch_ids=None):
        """Claim free coupons (all ready ones, or the selected subset)."""
        with self.lock:
            client = self._client(login_id)
            claimed, skipped, uncertain = [], [], []
            with client._session() as (http, identity, current):
                rows = self._query_pool(http, identity, current)
                ready = claimable(rows)
                if batch_ids is not None:
                    wanted = set(batch_ids)
                    ready = [row for row in ready if row['batch_id'] in wanted]
                    skipped.extend(sorted(wanted - {r['batch_id'] for r in ready}))
                pending = {}
                if self.storage is not None:
                    pending = self.storage.load_activity_data(self._pending_key(login_id)) or {}
                for row in ready:
                    batch_id = row['batch_id']
                    if batch_id in pending:
                        uncertain.append(batch_id)  # earlier unknown result: verify, don't replay
                        continue
                    if self.storage is not None:
                        pending[batch_id] = {'name': row['name'],
                                             'at': datetime.now(SHANGHAI).isoformat()}
                        self.storage.save_activity_data(self._pending_key(login_id), pending)
                    try:
                        result = self._post(
                            http, RECEIVE_PATH + encode_packet(identity['number']),
                            {'oprType': '2', 'batchID': batch_id,
                             'areaCode': '100', 'payCode': '11'}, current)
                    except CouponError as error:
                        if error.code == 'UPSTREAM_NETWORK':
                            uncertain.append(batch_id)
                            continue
                        raise
                    code = str(result.get('retCode'))
                    if code in ('000000', '0'):
                        claimed.append(row)
                        pending.pop(batch_id, None)
                    elif code == ALREADY_CLAIMED_CODE:
                        skipped.append(batch_id)
                        pending.pop(batch_id, None)
                    else:
                        skipped.append(batch_id)
                        pending.pop(batch_id, None)
                    if self.storage is not None:
                        self.storage.save_activity_data(self._pending_key(login_id), pending)
                if uncertain:
                    # Verify uncertain claims against the pool instead of replaying.
                    verify = {row['batch_id']: row for row in self._query_pool(http, identity, current)}
                    still = []
                    for batch_id in uncertain:
                        row = verify.get(batch_id)
                        if row is not None and row['obtained'] > 0:
                            claimed.append(row)
                            pending.pop(batch_id, None)
                        else:
                            still.append(batch_id)
                    uncertain = still
                    if self.storage is not None:
                        self.storage.save_activity_data(self._pending_key(login_id), pending)
            for row in claimed:
                amount = f"{row['value']}{row['unit']}" if row['value'] else ''
                if self.notify is not None:
                    self.notify.record_event(login_id, '领券中心',
                                             f"已领 {row['name']} {amount}".strip())
                if self.ledger is not None:
                    try:
                        value = Decimal(str(row['value'])) if row['value'] else None
                    except InvalidOperation:
                        value = None
                    self.ledger.record(login_id, '领券中心', row['name'],
                                       amount=value, unit=row['unit'] or '张',
                                       category='voucher')
            return {'claimed': [{'batch_id': r['batch_id'], 'name': r['name'],
                                 'amount': f"{r['value']}{r['unit']}"} for r in claimed],
                    'skipped': skipped, 'uncertain': uncertain,
                    'message': f"本次领取 {len(claimed)} 张免费券"
                               + (f'，{len(uncertain)} 张结果待核实（未重放）' if uncertain else '')}
