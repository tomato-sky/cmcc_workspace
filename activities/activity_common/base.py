"""Generic activity scheduler + plugin factory.

Client contract (implemented per activity in its own client.py):
  client_factory(context) -> client with
    connect()          context manager yielding the client
    observe()          -> {'done': bool, 'eligible': bool|None,
                           'summary': str, 'fields': {label: value},
                           'prizes': [{'name': str, 'status': str}],
                           'remaining': int|None}
    perform(kind, payload, before_submit) -> same shape plus 'message';
                           MUST call before_submit() before the first
                           business write so the intent is persisted.
  context carries provider/cache/login_id/settings/state accessors.

Rules enforced here for every activity: daily/weekly period idempotence,
write-intent persisted before submission, uncertain results are only
reconciled by read-only observe (never replayed), ineligible / rate-limited
accounts are blocked for the rest of the day, late start and restored
logins catch up after checking official progress, and confirmed prizes are
recorded into the cross-activity ledger + notify event stream.
"""
from copy import deepcopy
from datetime import date, datetime, time, timedelta
import logging
import re
from threading import Event, RLock, Thread

from flask import Blueprint, jsonify, render_template, request

from recharge.cmcc import SHANGHAI
from workspace.accounts.pool import accounts_load_error
from workspace.accounts.storage import LoginStorageError
from workspace.feature_runtime import bind_regular_executor, feature_running, shutdown_regular_executor
from workspace.http_transport import RequestException

from .region import account_region, region_applicable, region_options


class ActivityError(Exception):
    def __init__(self, message, code='ACTIVITY_ERROR', status=502, *, uncertain=False):
        super().__init__(message)
        self.code, self.status, self.uncertain = code, status, uncertain


# Written when an uncertain outcome blocks resubmission. Records carry no
# period/uncertain fields, so this fixed text plus an empty code is how a
# later self-heal tells a block record from a genuine uncertain result
# (which always records the official/network error code).
UNCERTAIN_BLOCK_MESSAGE = '上次提交结果待核实，本次仅查询，不重复提交。'


def mask_text(value):
    return re.sub(r'1[3-9]\d{9}', lambda m: m[0][:3] + '****' + m[0][-4:], str(value))[:500]


class ClientContext:
    def __init__(self, scheduler, login_id):
        self.scheduler, self.login_id = scheduler, login_id
        self.provider = lambda: scheduler.credentials(login_id)
        self.cache = scheduler.cache
        self.app = scheduler.app
        # Host hook that force-refreshes the shared APP credential once
        # (session coordinator's recover_activity_identity); activity
        # clients use it when an SSO exchange rejects the APP cookie.
        self.recover = (scheduler.app.extensions.get('app_identity_recover')
                        if scheduler.app is not None else None)
        self.settings = dict(scheduler.data['settings'])

    def state_get(self, key, default=None):
        with self.scheduler.lock:
            return deepcopy(self.scheduler.data['client_state'].get(self.login_id, {}).get(key, default))

    def state_set(self, key, value):
        with self.scheduler.lock:
            updated = deepcopy(self.scheduler.data)
            updated['client_state'].setdefault(self.login_id, {})[key] = deepcopy(value)
            self.scheduler._commit(updated)


class ActivityScheduler:
    """spec keys: id, title, period ('day'|'week'), auto_kind, actions
    {kind: label}, default_enabled, start_time, extra_settings
    {key: (kind, default, label)} kind in bool/int/str, start_at, end_at,
    note, max_attempts."""

    def __init__(self, spec, credentials, accounts, *, storage=None, cache=None,
                 client_factory=None, now=None, executor=None, app=None,
                 ledger=None, notify=None):
        self.spec, self.credentials, self.accounts = spec, credentials, accounts
        self.storage, self.cache, self.app = storage, cache, app
        self.ledger, self.notify = ledger, notify
        self.client_factory = client_factory
        self.now = now or (lambda: datetime.now(SHANGHAI))
        self.lock, self.quit, self.wake, self.thread = RLock(), Event(), Event(), None
        self.executor, self._owns_executor = bind_regular_executor(
            executor, max_workers=8, thread_name_prefix=spec['id'])
        self.running, self.restored, self.readiness = set(), set(), {}
        self.cancellations = {}
        self.warning = self.load_error = ''
        defaults = {'enabled': spec.get('default_enabled', True),
                    'start_time': spec.get('start_time', '08:05')}
        for key, (_kind, default, _label) in spec.get('extra_settings', {}).items():
            defaults[key] = default
        self.default_settings = defaults
        self.data = {'settings': dict(defaults), 'observations': {}, 'attempts': {},
                     'records': {}, 'client_state': {}, 'region_overrides': {},
                     'account_selection': []}
        if storage is not None:
            try:
                saved = storage.load_activity_data(spec['id'])
                if saved is not None:
                    if not isinstance(saved, dict) or any(
                            not isinstance(saved.get(key), dict)
                            for key in ('settings', 'observations', 'attempts', 'records')):
                        raise LoginStorageError(f"{spec['title']}数据格式无效，已保留原数据库。")
                    saved.setdefault('client_state', {})
                    saved.setdefault('region_overrides', {})
                    selection = saved.setdefault('account_selection', [])
                    if (not isinstance(selection, list)
                            or any(not isinstance(item, str) for item in selection)):
                        raise LoginStorageError(
                            f"{spec['title']}执行号码配置无效，已保留原数据库。")
                    saved['settings'] = {**defaults, **saved['settings']}
                    self._validate_settings(saved['settings'])
                    self.data = saved
                known = {account['id'] for account in self.accounts()}
                if not accounts_load_error(self.accounts):
                    updated = deepcopy(self.data)
                    for key in ('observations', 'attempts', 'records', 'client_state', 'region_overrides'):
                        updated[key] = {owner: value for owner, value in updated[key].items()
                                        if owner in known}
                    updated['account_selection'] = [
                        item for item in updated['account_selection'] if item in known]
                    for periods in updated['attempts'].values():
                        for attempt in periods.values():
                            if isinstance(attempt, dict) and attempt.get('state') == 'running':
                                attempt.update(
                                    state='uncertain' if attempt.get('submitted') else 'failed',
                                    uncertain=bool(attempt.get('submitted')),
                                    message='上次执行中断，将先核对官方记录，不自动重复提交。')
                    self._commit(updated)
            except (LoginStorageError, ActivityError) as error:
                self.warning = self.load_error = str(error)

    # -- settings ---------------------------------------------------------
    def _validate_settings(self, payload):
        if not isinstance(payload, dict) or type(payload.get('enabled')) is not bool \
                or not isinstance(payload.get('start_time'), str) \
                or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', payload['start_time']):
            raise ActivityError('请填写自动开关与 HH:MM 开始时间。', 'INVALID_SETTINGS', 400)
        result = {'enabled': payload['enabled'], 'start_time': payload['start_time']}
        for key, (kind, _default, label) in self.spec.get('extra_settings', {}).items():
            value = payload.get(key)
            if kind == 'bool' and type(value) is not bool:
                raise ActivityError(f'设置「{label}」须为开关。', 'INVALID_SETTINGS', 400)
            if kind == 'int' and (type(value) is not int or not 0 <= value <= 100000):
                raise ActivityError(f'设置「{label}」须为非负整数。', 'INVALID_SETTINGS', 400)
            if kind == 'str' and (not isinstance(value, str) or len(value) > 200):
                raise ActivityError(f'设置「{label}」须为短文本。', 'INVALID_SETTINGS', 400)
            result[key] = value
        return result

    def update_settings(self, payload):
        settings = self._validate_settings(payload)
        if self.load_error:
            raise ActivityError(self.load_error, 'STORAGE_ERROR', 503)
        with self.lock:
            updated = deepcopy(self.data)
            updated['settings'] = settings
            self._commit(updated)
        self.wake.set()
        return {'message': '设置已保存，应用于所有有效账号。', 'settings': settings}

    # -- persistence ------------------------------------------------------
    def _commit(self, updated):
        if self.load_error:
            raise ActivityError(self.load_error, 'STORAGE_ERROR', 503)
        cutoff = (self.now().date() - timedelta(days=180)).isoformat()
        for login_id in list(updated['attempts']):
            periods = updated['attempts'][login_id]
            updated['attempts'][login_id] = {
                key: value for key, value in periods.items()
                if not (re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(key)) and str(key) < cutoff)
                or not isinstance(value, dict) or value.get('uncertain') or value.get('submitted')}
        if self.storage is not None:
            try:
                self.storage.save_activity_data(self.spec['id'], updated)
            except LoginStorageError as error:
                self.warning = self.load_error = str(error)
                raise
        self.data = updated

    # -- period / metadata --------------------------------------------------
    def period_key(self, moment=None):
        moment = moment or self.now()
        if self.spec.get('period') == 'week':
            monday = moment.date() - timedelta(days=moment.weekday())
            return 'week:' + monday.isoformat()
        return moment.date().isoformat()

    def metadata(self):
        now = self.now()
        start = datetime.fromisoformat(self.spec['start_at']) if self.spec.get('start_at') else None
        end = datetime.fromisoformat(self.spec['end_at']) if self.spec.get('end_at') else None
        ended = bool(end and now >= end)
        return {'title': self.spec['title'], 'active': not ended and (start is None or now >= start),
                'ended': ended, 'start_at': self.spec.get('start_at'), 'end_at': self.spec.get('end_at'),
                'end_reason': self.spec.get('note', '') if ended else '',
                'note': self.spec.get('note', ''), 'server_time': now.isoformat(),
                'region': self.spec.get('region')}

    def _available(self):
        if self.quit.is_set() or not feature_running():
            raise ActivityError('功能已停止，本次不再执行。', 'STOPPED', 409)
        if self.load_error:
            raise ActivityError(self.load_error, 'STORAGE_ERROR', 503)
        meta = self.metadata()
        if not meta['active']:
            raise ActivityError('活动已结束。' + self.spec.get('note', '') if meta['ended']
                                else '活动尚未开始。', 'ACTIVITY_CLOSED', 409)

    def _account(self, login_id):
        account = next((a for a in self.accounts() if a['id'] == login_id), None)
        if account is None or account['status'] != 'active':
            raise ActivityError('请先恢复该共享账号登录。', 'APP_LOGIN_REQUIRED', 401)
        return account

    def _done(self, login_id, period):
        observed = self.data['observations'].get(login_id, {})
        return observed.get('period') == period and observed.get('done') is True

    # -- region scoping -----------------------------------------------------
    def _region_of(self, account):
        override = self.data.get('region_overrides', {}).get(account['id'], '')
        region = account_region(account, override)
        region['applicable'] = region_applicable(self.spec.get('region'), region)
        return region

    def set_region(self, login_id, code):
        if not self.spec.get('region'):
            raise ActivityError('该活动不限地区。', 'REGION_NOT_APPLICABLE', 400)
        self._account(login_id)
        code = str(code or '').strip()
        valid = {option['code'] for option in region_options()}
        if code and code not in valid:
            raise ActivityError('请选择列表中的地区。', 'INVALID_REGION', 400)
        with self.lock:
            updated = deepcopy(self.data)
            overrides = updated.setdefault('region_overrides', {})
            if code:
                overrides[login_id] = code
            else:
                overrides.pop(login_id, None)
            self._commit(updated)
        self.wake.set()
        return {'message': '地区已保存，自动任务按此地区调度。' if code
                else '已恢复按账号归属地调度。'}

    def set_account_selection(self, login_ids):
        """Narrow automatic execution to selected accounts; [] = all.

        Daily tasks default to every valid account (no selection needed);
        this only ever narrows the scheduler, manual runs are unaffected.
        """
        if (not isinstance(login_ids, list)
                or any(not isinstance(item, str) for item in login_ids)):
            raise ActivityError('请提供执行号码列表。', 'INVALID_ACCOUNTS', 400)
        known = {account['id'] for account in self.accounts()}
        unknown = [item for item in login_ids if item not in known]
        if unknown:
            raise ActivityError('执行号码中有不存在的账号，请刷新后重试。',
                                'INVALID_ACCOUNTS', 400)
        if self.load_error:
            raise ActivityError(self.load_error, 'STORAGE_ERROR', 503)
        with self.lock:
            updated = deepcopy(self.data)
            updated['account_selection'] = list(dict.fromkeys(login_ids))
            self._commit(updated)
        self.wake.set()
        count = len(updated['account_selection'])
        return {'message': f'自动执行已限定为所选 {count} 个号码。' if count
                else '自动执行已恢复为全部有效号码。',
                'account_selection': updated['account_selection']}

    def _credential_configured(self, login_id):
        if not self.spec.get('channel_credential'):
            return True
        state = self.data.get('client_state', {}).get(login_id, {})
        return bool(state.get('channel_credential'))

    # -- status -------------------------------------------------------------
    def status(self):
        now, accounts = self.now(), self.accounts()
        period = self.period_key(now)
        with self.lock:
            rows = []
            for account in accounts:
                login_id = account['id']
                records = deepcopy(self.data['records'].get(login_id, []))
                row = {key: account.get(key, '') for key in ('id', 'name', 'phone_masked', 'status')}
                row.update(observation=deepcopy(self.data['observations'].get(login_id, {})),
                           attempt=deepcopy(self.data['attempts'].get(login_id, {}).get(period, {})),
                           running=login_id in self.running,
                           region=self._region_of(account),
                           credential_configured=self._credential_configured(login_id),
                           last_result=records[-1] if records else {}, records=records)
                rows.append(row)
            return {'accounts': rows, 'settings': deepcopy(self.data['settings']),
                    'campaign': self.metadata(), 'actions': self.spec.get('actions', {}),
                    'region': self.spec.get('region'),
                    'region_options': region_options() if self.spec.get('region') else [],
                    'channel_credential': self.spec.get('channel_credential'),
                    'prompt_payload': self.spec.get('prompt_payload'),
                    'extra_settings': {key: {'kind': kind, 'label': label}
                                       for key, (kind, _d, label)
                                       in self.spec.get('extra_settings', {}).items()},
                    'account_selection': list(self.data.get('account_selection') or []),
                    'period': period, 'server_time': now.isoformat(), 'warning': self.warning}

    # -- recording ------------------------------------------------------------
    def _observe(self, login_id, period, value):
        observed = {'period': period, 'done': bool(value.get('done')),
                    'eligible': value.get('eligible'),
                    'summary': mask_text(value.get('summary', '')),
                    'fields': {str(k)[:40]: mask_text(v) for k, v in (value.get('fields') or {}).items()},
                    'remaining': value.get('remaining'),
                    'prizes': [{'name': mask_text(p.get('name', '')), 'status': mask_text(p.get('status', ''))}
                               for p in value.get('prizes') or [] if isinstance(p, dict)],
                    'at': self.now().isoformat()}
        with self.lock:
            updated = deepcopy(self.data)
            updated['observations'][login_id] = observed
            self._commit(updated)
        return observed

    def _record(self, login_id, period, state, text, *, code='', uncertain=False,
                submitted=False, counted=False, prizes=None):
        with self.lock:
            updated = deepcopy(self.data)
            attempt = updated['attempts'].setdefault(login_id, {}).setdefault(period, {})
            if counted:
                attempt['count'] = attempt.get('count', 0) + 1
            attempt.update(state=state, message=mask_text(text), code=str(code)[:80],
                           uncertain=uncertain, submitted=submitted,
                           finished_at=self.now().isoformat())
            if state in ('ineligible', 'rate_limited', 'verification_required',
                         'login_required'):
                # Auth failure is not retried automatically today; a
                # restored login clears the block (login_restored/tick).
                attempt['blocked_date'] = self.now().date().isoformat()
            entry = {'at': self.now().isoformat(), 'state': state,
                     'message': mask_text(text), 'code': str(code)[:80]}
            if prizes:
                entry['prizes'] = prizes
            entries = updated['records'].setdefault(login_id, [])
            # Identical consecutive failures are one log line, not a flood:
            # the attempt row above still carries the latest timestamp.
            duplicate = bool(entries) and state in (
                'failed', 'login_required', 'waiting', 'rate_limited',
                'verification_required', 'ineligible') and all(
                    entries[-1].get(key) == entry[key]
                    for key in ('state', 'message', 'code'))
            if not duplicate:
                entries.append(entry)
            updated['records'][login_id] = entries[-120:]
            self._commit(updated)

    def _award(self, login_id, prizes):
        for prize in prizes or []:
            name = str(prize.get('name', '')).strip()
            if not name:
                continue
            if self.ledger is not None:
                try:
                    self.ledger.record(login_id, self.spec['title'], name,
                                       amount=prize.get('amount'), unit=prize.get('unit', ''),
                                       category=prize.get('category', ''))
                except Exception:
                    logging.getLogger(__name__).exception('台账记录失败')
            if self.notify is not None:
                try:
                    self.notify.record_event(login_id, self.spec['title'], f'已确认 {name}')
                except Exception:
                    logging.getLogger(__name__).exception('推送事件记录失败')

    def _heal_poisoned_uncertain(self, login_id, period):
        """Undo an uncertain flag the old ``uncertain or submitted`` block
        wrote over a definite failure, proven from this period's records.

        Records are per login (no period field), so the period window is
        cut by timestamp. Heal only when every link is provable: the
        attempt is uncertain with no error code (the block record clears
        it), no record in the window is a genuine uncertain result
        (state uncertain with an official/network code), and after the
        last definite failure there are only empty-code uncertain
        records (block records and refresh carry-overs), at least one
        of them the fixed block text. A running intent after that
        failure, any other state, missing/truncated history, or an
        unreadable timestamp all keep the block: when in doubt, the
        uncertain outcome is still never replayed.
        """
        with self.lock:
            attempt = self.data['attempts'].get(login_id, {}).get(period, {})
            if attempt.get('state') != 'uncertain' \
                    or not attempt.get('uncertain') or attempt.get('code'):
                return False
            start = datetime.combine(
                date.fromisoformat(period.removeprefix('week:')),
                time.min, tzinfo=SHANGHAI)
            entries = []
            for entry in self.data['records'].get(login_id, []):
                if not isinstance(entry, dict):
                    return False
                try:
                    at = datetime.fromisoformat(str(entry.get('at', '')))
                except ValueError:
                    return False
                if at.tzinfo is None:
                    at = at.replace(tzinfo=SHANGHAI)
                if at >= start:
                    entries.append(entry)
            if any(entry.get('state') == 'uncertain' and entry.get('code')
                   for entry in entries):
                return False
            failed = [index for index, entry in enumerate(entries)
                      if entry.get('state') == 'failed']
            if not failed:
                return False
            tail = entries[failed[-1] + 1:]
            if not tail or any(entry.get('state') != 'uncertain'
                               or entry.get('code') for entry in tail) \
                    or not any(entry.get('message') == UNCERTAIN_BLOCK_MESSAGE
                               for entry in tail):
                return False
        self._record(login_id, period, 'ready',
                     '已自愈：上次为明确失败被旧版误标待核实，已解除拦截。',
                     uncertain=False, submitted=False)
        return True

    # -- execution --------------------------------------------------------------
    def run(self, login_id, kind='refresh', payload=None):
        kinds = {'refresh', *self.spec.get('actions', {})}
        if not isinstance(login_id, str) or kind not in kinds:
            raise ActivityError('请选择账号及操作。', 'INVALID_OPERATION', 400)
        if payload is not None and not isinstance(payload, dict):
            raise ActivityError('操作参数须为对象。', 'INVALID_OPERATION', 400)
        self._available()
        account = self._account(login_id)
        region = self._region_of(account)
        if region['applicable'] is False:
            label = (self.spec.get('region') or {}).get('label', '指定地区')
            raise ActivityError(
                f"该账号归属{region['name']}，本活动仅限{label}，已自动跳过；"
                '如归属地有误可在本页手动选择地区。', 'REGION_MISMATCH', 409)
        accepted = self._enqueue(login_id, kind, payload or {})
        self.wake.set()
        label = '核对官方进度' if kind == 'refresh' else self.spec['actions'][kind]
        return {'message': f'已安排{label}，先核对官方状态。' if accepted
                else '该账号正在处理，请稍候。'}

    def refresh(self):
        self._available()
        queued = sum(self._enqueue(a['id'], 'refresh', {})
                     for a in self.accounts() if a['status'] == 'active'
                     and self._region_of(a)['applicable'] is not False)
        self.wake.set()
        return {'message': f'已安排查询 {queued} 个有效账号。'}

    def login_restored(self, login_id):
        self._account(login_id)
        with self.lock:
            self.restored.add(login_id)
            # Catch up today even if an earlier auth failure blocked the
            # account for the rest of the day.
            attempt = self.data['attempts'].get(login_id, {}).get(
                self.period_key(), {})
            if attempt.get('state') == 'login_required':
                updated = deepcopy(self.data)
                current = updated['attempts'][login_id][self.period_key()]
                current.pop('blocked_date', None)
                current['state'] = 'ready'
                current['count'] = 0
                self._commit(updated)
        self.wake.set()

    def _enqueue(self, login_id, kind, payload):
        with self.lock:
            if self.quit.is_set() or self.load_error or login_id in self.running:
                return False
            self.running.add(login_id)
        try:
            self.executor.submit(self._perform, login_id, kind, payload)
        except RuntimeError:
            with self.lock:
                self.running.discard(login_id)
            raise
        return True

    def _classify(self, error):
        code = str(getattr(error, 'code', 'NETWORK_ERROR' if isinstance(error, RequestException)
                           else 'ACTIVITY_ERROR'))
        uncertain = isinstance(error, RequestException) or bool(getattr(error, 'uncertain', False))
        if uncertain:
            state = 'uncertain'
        elif code == 'CAMPAIGN_LOGIN_PENDING':
            # Waiting for the daily credential preparation (e.g. Star Day
            # session for 全球通补签): not a failure, retry later today.
            state = 'waiting'
        elif getattr(error, 'status', None) == 401 or code in ('APP_LOGIN_REQUIRED',
                                                               'ACTIVITY_LOGIN_REQUIRED'):
            state = 'login_required'
        elif code in ('INELIGIBLE', 'NOT_ELIGIBLE') or '不符合' in str(error) and '资格' in str(error):
            state = 'ineligible'
        elif code == 'VERIFICATION_REQUIRED' or re.search(r'验证码|滑块', str(error)):
            state = 'verification_required'
        elif code in ('RATE_LIMITED', '-800', '429', '8053') or re.search(r'请求频繁|访问过于频繁|风控', str(error)):
            state = 'rate_limited'
        else:
            state = 'failed'
        return state, code, uncertain

    def _perform(self, login_id, kind, payload):
        period = self.period_key()
        automatic = kind in ('automatic', 'restored')
        try:
            self._available()
            self._account(login_id)
            with self.lock:
                old = deepcopy(self.data['attempts'].get(login_id, {}).get(period, {}))
                settings = dict(self.data['settings'])
            # Heal before the block check so the same click (draw or
            # refresh) that proves the poisoned chain also proceeds.
            if self._heal_poisoned_uncertain(login_id, period):
                with self.lock:
                    old = deepcopy(
                        self.data['attempts'].get(login_id, {}).get(period, {}))
            if kind in ('automatic', 'restored'):
                restored = kind == 'restored'
                kind = self.spec.get('auto_kind', 'action')
                if not settings['enabled']:
                    return
                if not restored and old.get('blocked_date') == self.now().date().isoformat():
                    return
                if not restored and old.get('count', 0) >= self.spec.get('max_attempts', 3):
                    return
            client = self.client_factory(ClientContext(self, login_id))
            with client.connect():
                observation = client.observe()
                self._observe(login_id, period, observation)
                if observation.get('eligible') is False:
                    self._record(login_id, period, 'ineligible',
                                 observation.get('summary') or '官方确认不符合活动资格，今日暂停自动检查。',
                                 code='INELIGIBLE')
                    return
                if kind == 'refresh':
                    keep = old.get('state') if old.get('state') in (
                        'ineligible', 'rate_limited', 'uncertain') else 'ready'
                    self._record(login_id, period, 'completed' if observation.get('done') else keep,
                                 observation.get('summary') or '已更新官方进度。',
                                 code=old.get('code', ''), uncertain=bool(old.get('uncertain')),
                                 # submitted only rides along with a truly
                                 # uncertain result; a definite failure's
                                 # leftover submitted flag is healed here.
                                 submitted=bool(old.get('uncertain')
                                                and old.get('submitted')))
                    return
                if observation.get('done') and not self.spec.get('repeatable'):
                    self._record(login_id, period, 'completed',
                                 observation.get('summary') or '本期已完成，奖品以官方记录为准。')
                    return
                # Only an uncertain outcome blocks resubmission. A leftover
                # submitted flag with uncertain=False means the official
                # side already gave a definite answer (e.g. an explicit
                # failure), so retrying cannot double-spend anything.
                if old.get('uncertain'):
                    self._record(login_id, period, 'uncertain',
                                 UNCERTAIN_BLOCK_MESSAGE,
                                 uncertain=True, submitted=True)
                    return
                submitted = []

                def before_submit():
                    if not submitted:
                        submitted.append(True)
                        self._record(login_id, period, 'running', '已提交，正在接收官方结果。',
                                     submitted=True, uncertain=True, counted=True)

                try:
                    result = client.perform(kind, payload, before_submit) or {}
                except (ActivityError, RequestException) as error:
                    state, code, uncertain = self._classify(error)
                    if not submitted:
                        # Nothing was written yet: a plain failure, safe to retry later.
                        self._record(login_id, period, state, str(error), code=code,
                                     counted=kind != 'refresh' and state != 'waiting')
                        return
                    # A definite official answer settles the submission:
                    # clear submitted so the next run may retry instead of
                    # being misread as an unresolved write forever.
                    self._record(login_id, period, state, str(error), code=code,
                                 uncertain=uncertain, submitted=uncertain)
                    if uncertain:
                        try:
                            reconciled = client.observe()
                            self._observe(login_id, period, reconciled)
                            if reconciled.get('done'):
                                self._record(login_id, period, 'completed',
                                             reconciled.get('summary') or '已核实本期完成。',
                                             prizes=reconciled.get('prizes'))
                                self._award(login_id, reconciled.get('prizes'))
                        except (ActivityError, RequestException):
                            pass
                    return
                if result.get('observation'):
                    observation = result['observation']
                    self._observe(login_id, period, observation)
                else:
                    try:
                        observation = client.observe()
                        self._observe(login_id, period, observation)
                    except (ActivityError, RequestException):
                        observation = result
                prizes = result.get('prizes') or observation.get('prizes') or []
                done = bool(result.get('done', observation.get('done')))
                self._record(login_id, period, 'completed' if done else 'ready',
                             result.get('message') or observation.get('summary') or '已执行。',
                             prizes=prizes)
                if prizes:
                    self._award(login_id, prizes)
        except (ActivityError, RequestException, LoginStorageError) as error:
            code = str(getattr(error, 'code', ''))
            if code in ('STOPPED', 'ACTIVITY_CLOSED'):
                return
            if isinstance(error, LoginStorageError):
                self.warning = self.load_error = str(error)
                return
            state, code, uncertain = self._classify(error)
            with self.lock:
                intent = deepcopy(self.data['attempts'].get(login_id, {}).get(period, {}))
            # Connect/observe failures count toward the automatic attempt
            # budget too; otherwise a credential failure re-enqueues on
            # every scheduler tick and floods the record log. Waiting for
            # daily credential preparation is not an attempt.
            self._record(login_id, period,
                         'uncertain' if intent.get('uncertain') else state, str(error),
                         code=code, uncertain=bool(intent.get('uncertain')),
                         submitted=bool(intent.get('uncertain')
                                        and intent.get('submitted')),
                         counted=automatic and state != 'waiting'
                         and not intent.get('uncertain'))
        finally:
            with self.lock:
                self.running.discard(login_id)
            self.wake.set()

    # -- scheduling ---------------------------------------------------------------
    def _second_run_due(self, attempt, settings, now):
        """A later same-day window (e.g. Saturday-noon draw) reopens a
        period the morning run already completed. Due only when the
        last finish predates today's window, so the window run itself
        (finished at/after the window) never loops."""
        second = self.spec.get('second_run')
        if not second or now.weekday() not in second.get('weekdays', ()):
            return False
        gate = second.get('setting')
        if gate and not settings.get(gate):
            return False
        hour, minute = (int(part) for part in second['time'].split(':'))
        window = now.replace(hour=hour, minute=minute, second=0,
                             microsecond=0)
        if now < window:
            return False
        try:
            finished = datetime.fromisoformat(
                str(attempt.get('finished_at', '')))
        except ValueError:
            return False
        if finished.tzinfo is None:
            finished = finished.replace(tzinfo=SHANGHAI)
        return finished < window

    def tick(self):
        now = self.now()
        if self.quit.is_set() or self.load_error or accounts_load_error(self.accounts) \
                or not feature_running() or not self.metadata()['active']:
            return
        period = self.period_key(now)
        accounts = self.accounts()
        known = {a['id'] for a in accounts}
        with self.lock:
            stale = (set(self.data['observations']) | set(self.data['attempts'])
                     | set(self.data['records'])) - known
        for owner in stale:
            if not self.busy_login(owner):
                self.forget(owner)
        with self.lock:
            previous, self.readiness = self.readiness, {a['id']: a['status'] for a in accounts}
            settings = dict(self.data['settings'])
        if not settings['enabled']:
            with self.lock:
                self.restored.clear()
            return
        due = now.strftime('%H:%M') >= settings['start_time']
        weekdays = self.spec.get('weekdays')
        if weekdays is not None and now.weekday() not in weekdays:
            due = False
        selection = set(self.data.get('account_selection') or [])
        for account in accounts:
            login_id = account['id']
            if selection and login_id not in selection:
                continue
            if account['status'] != 'active' or self.busy_login(login_id):
                continue
            if self._region_of(account)['applicable'] is not True:
                # Region-limited activity: mismatch (or unconfirmed region)
                # accounts are skipped automatically, never probed.
                continue
            if not self._credential_configured(login_id):
                continue
            # A poisoned uncertain record must not block automatic
            # catch-up for the rest of the period either; healing is a
            # local record fix and sends nothing to the official side.
            self._heal_poisoned_uncertain(login_id, period)
            with self.lock:
                restored = login_id in self.restored or previous.get(login_id) not in (None, 'active')
                self.restored.discard(login_id)
                if self._done(login_id, period) and not self.spec.get('repeatable'):
                    continue
                attempt = self.data['attempts'].get(login_id, {}).get(period, {})
                if not restored and attempt.get('blocked_date') == now.date().isoformat():
                    continue
                if attempt.get('state') == 'uncertain' \
                        or attempt.get('uncertain'):
                    continue
                if attempt.get('state') == 'completed' and not \
                        self._second_run_due(attempt, settings, now):
                    continue
                if attempt.get('count', 0) >= self.spec.get('max_attempts', 3):
                    continue
                if not restored and attempt.get('state') in ('failed', 'waiting'):
                    # Back off instead of re-running (and re-logging) on
                    # every 5s tick; catch-up still happens later today,
                    # e.g. after the daily credential preparation time.
                    try:
                        finished = datetime.fromisoformat(attempt.get('finished_at', ''))
                    except ValueError:
                        finished = None
                    if finished is not None and now - finished < timedelta(minutes=30):
                        continue
            if due:
                self._enqueue(login_id, 'restored' if restored else 'automatic', {})

    def start(self):
        if self.thread is not None:
            return
        self.thread = Thread(target=self._loop, daemon=True, name=self.spec['id'] + '-clock')
        self.thread.start()

    def _loop(self):
        while not self.quit.is_set():
            self.wake.clear()
            try:
                if self.metadata()['ended']:
                    self.quit.set()
                    break
                self.tick()
            except (ActivityError, RequestException, LoginStorageError) as error:
                self.warning = str(error)
            except Exception:
                logging.getLogger(__name__).exception('%s 调度循环异常', self.spec['title'])
                self.warning = f"{self.spec['title']}后台调度发生异常，请查看日志。"
            if self.quit.is_set():
                break
            self.wake.wait(5.0)

    def busy_login(self, login_id):
        with self.lock:
            return login_id in self.running

    def forget(self, login_id):
        with self.lock:
            if login_id in self.running:
                raise ActivityError('该账号正在处理，请稍候再退出。', 'ACCOUNT_BUSY', 409)
            updated = deepcopy(self.data)
            for key in ('observations', 'attempts', 'records', 'client_state', 'region_overrides'):
                updated[key].pop(login_id, None)
            updated['account_selection'] = [
                item for item in updated.get('account_selection') or []
                if item != login_id]
            self._commit(updated)
            self.restored.discard(login_id)
            self.readiness.pop(login_id, None)

    def failure_count(self):
        period = self.period_key()
        with self.lock:
            return sum(self._region_of(a)['applicable'] is not False
                       and not self._done(a['id'], period) and
                       self.data['attempts'].get(a['id'], {}).get(period, {}).get('state') in
                       ('failed', 'ineligible', 'rate_limited', 'verification_required',
                        'login_required', 'uncertain') for a in self.accounts())

    def shutdown(self, wait=False):
        self.quit.set()
        self.wake.set()
        if self.thread is not None:
            self.thread.join(timeout=2)
        shutdown_regular_executor(self.executor, owns_executor=self._owns_executor,
                                  wait=wait, cancel_futures=True)


class ActivityController:
    def __init__(self, spec, client_factory, app, credentials, accounts, storage):
        self.deleted = False
        self.spec = spec
        self.cache = app.extensions.get('credential_cache')
        self.scheduler = ActivityScheduler(
            spec, credentials, accounts, storage=storage, cache=self.cache,
            client_factory=client_factory, app=app,
            executor=app.extensions.get('regular_executor'),
            ledger=app.extensions.get('ledger'), notify=app.extensions.get('notify'))

    def metadata(self):
        return self.scheduler.metadata()

    def busy_login(self, login_id):
        return self.scheduler.busy_login(login_id)

    def forget(self, login_id):
        self.scheduler.forget(login_id)
        for scope in self.spec.get('own_scopes', ()):
            if self.cache is not None:
                self.cache.forget(login_id, scope=scope)

    def stop(self, wait=True):
        self.scheduler.shutdown(wait=wait)


def make_register(spec, client_factory, *, folder, template, import_name):
    """Build register(app, credentials, accounts, storage) for one activity."""
    def register(app, credentials, accounts, storage):
        controller = ActivityController(spec, client_factory, app, credentials, accounts, storage)
        blueprint = Blueprint(folder, import_name, template_folder='templates',
                              static_folder='static',
                              static_url_path=f"/activities/{spec['id']}/static")

        @blueprint.before_request
        def available():
            if controller.deleted:
                raise ActivityError('该活动已永久移除。', 'PLATFORM_DELETED', 410)

        @blueprint.errorhandler(ActivityError)
        def error_handler(error):
            return jsonify(error=str(error), code=error.code), error.status

        @blueprint.get('/' + spec['id'])
        def page():
            return render_template(template)

        @blueprint.get(f"/api/{spec['id']}/status")
        def status():
            return jsonify(controller.scheduler.status())

        @blueprint.get(f"/api/{spec['id']}/meta")
        def metadata():
            return jsonify(controller.metadata())

        @blueprint.post(f"/api/{spec['id']}/settings")
        def settings():
            return jsonify(controller.scheduler.update_settings(request.get_json(silent=True)))

        @blueprint.post(f"/api/{spec['id']}/region")
        def region():
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                raise ActivityError('请提交账号及地区。', 'INVALID_REGION', 400)
            return jsonify(controller.scheduler.set_region(
                payload.get('id'), payload.get('province_code')))

        @blueprint.post(f"/api/{spec['id']}/accounts")
        def accounts_selection():
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                raise ActivityError('请提交执行号码。', 'INVALID_ACCOUNTS', 400)
            return jsonify(controller.scheduler.set_account_selection(
                payload.get('ids')))

        @blueprint.post(f"/api/{spec['id']}/refresh")
        def refresh():
            return jsonify(controller.scheduler.refresh())

        @blueprint.post(f"/api/{spec['id']}/run")
        def run():
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                raise ActivityError('请提交账号及操作。', 'INVALID_OPERATION', 400)
            return jsonify(controller.scheduler.run(payload.get('id'),
                                                    payload.get('kind', 'refresh'),
                                                    payload.get('payload')))

        app.register_blueprint(blueprint)
        return controller
    return register
