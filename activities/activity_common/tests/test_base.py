"""Shared scheduler rules: idempotence, uncertain no-replay, blocking."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta
import unittest

from flask import Flask

from activities.activity_common.base import (
    ActivityError, ActivityScheduler, UNCERTAIN_BLOCK_MESSAGE)
from recharge.cmcc import SHANGHAI
from workspace.feature_control import FeatureControl

SPEC = {'id': 'demo-act', 'title': '示例活动', 'period': 'day', 'auto_kind': 'action',
        'actions': {'action': '执行'}, 'default_enabled': True, 'start_time': '08:00',
        'extra_settings': {'auto_redeem': ('bool', False, '自动兑换')}}


class InlineExecutor:
    def submit(self, function, *args):
        function(*args)

    def shutdown(self, **kwargs):
        pass


class MemoryStorage:
    def __init__(self):
        self.value = None

    def load_activity_data(self, _key):
        return deepcopy(self.value)

    def save_activity_data(self, _key, value):
        self.value = deepcopy(value)


class FakeClient:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.performed = 0
        self.connects = 0

    @contextmanager
    def connect(self):
        self.connects += 1
        if self.behaviour.get('connect_error'):
            raise self.behaviour['connect_error']
        yield self

    def observe(self):
        return dict(self.behaviour['observation'])

    def perform(self, kind, payload, before_submit):
        self.performed += 1
        before_submit()
        if self.behaviour.get('error'):
            raise self.behaviour['error']
        return {'done': True, 'message': '完成', 'prizes': [{'name': '2元话费券'}]}


def make_scheduler(behaviour, storage=None, spec=None, moment=None):
    client = FakeClient(behaviour)
    scheduler = ActivityScheduler(
        spec or SPEC, lambda _id: {'phone': '18500002237', 'cookie': 'JSESSIONID=x'},
        lambda: [{'id': 'a1', 'name': '号1', 'phone_masked': '185****2237',
                  'status': 'active'}],
        storage=storage or MemoryStorage(), client_factory=lambda _ctx: client,
        now=lambda: moment or datetime(2026, 12, 30, 9, 0, tzinfo=SHANGHAI),
        executor=InlineExecutor())
    return scheduler, client


class SchedulerTests(unittest.TestCase):
    def test_action_completes_and_records_prize(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True, 'summary': '待做'}})
        scheduler.run('a1', 'action')
        row = scheduler.status()['accounts'][0]
        self.assertEqual(client.performed, 1)
        self.assertEqual(row['last_result']['state'], 'completed')
        self.assertEqual(row['last_result']['prizes'][0]['name'], '2元话费券')

    def test_done_observation_skips_write(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': True, 'eligible': True, 'summary': '已完成'}})
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 0)

    def test_uncertain_result_is_never_replayed(self):
        error = ActivityError('请求中断', 'RESULT_UNCERTAIN', uncertain=True)
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}, 'error': error})
        scheduler.run('a1', 'action')
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 1)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'uncertain')
        self.assertTrue(row['attempt']['uncertain'])
        self.assertTrue(row['attempt']['submitted'])

    def test_definite_failure_after_submit_clears_submitted_and_retries(self):
        # 官方明确失败（如「插件不存在」）不是结果不确定：submitted 必须
        # 清掉，下一次执行能正常提交，而不是被误报「待核实」永久挡住。
        error = ActivityError('插件不存在', 'FAILED', 409)
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}, 'error': error})
        scheduler.run('a1', 'action')
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'failed')
        self.assertFalse(row['attempt']['uncertain'])
        self.assertFalse(row['attempt']['submitted'])
        client.behaviour.pop('error')
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 2)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'completed')

    def test_legacy_submitted_definite_failure_is_not_blocked(self):
        # 旧版本留下的记录：submitted=True 但 uncertain=False、state=failed。
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}})
        scheduler._record('a1', scheduler.period_key(), 'failed', '插件不存在',
                          code='FAILED', submitted=True, counted=True)
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 1)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'completed')
        self.assertFalse(row['attempt']['submitted'])

    def test_refresh_heals_legacy_submitted_flag(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True, 'summary': '待做'}})
        scheduler._record('a1', scheduler.period_key(), 'failed', '插件不存在',
                          code='FAILED', submitted=True, counted=True)
        scheduler.run('a1', 'refresh')
        self.assertEqual(client.performed, 0)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'ready')
        self.assertFalse(row['attempt']['uncertain'])
        self.assertFalse(row['attempt']['submitted'])

    def test_tick_retries_legacy_submitted_definite_failure(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}})
        scheduler.data['attempts']['a1'] = {scheduler.period_key(): {
            'state': 'failed', 'message': '插件不存在', 'code': 'FAILED',
            'uncertain': False, 'submitted': True, 'count': 1,
            'finished_at': '2026-12-30T08:00:00+08:00'}}
        scheduler.tick()
        self.assertEqual(client.performed, 1)


    def test_second_run_window_reopens_completed_period_once(self):
        # Saturday-noon draw: morning completion must not block the
        # noon window, and the noon finish must not loop.
        spec = {**SPEC, 'repeatable': True,
                'second_run': {'weekdays': (5,), 'time': '12:00',
                               'setting': 'auto_redeem'},
                'extra_settings': {'auto_redeem': ('bool', True, '自动抽奖')}}
        saturday_noon = datetime(2027, 1, 2, 12, 1, tzinfo=SHANGHAI)
        scheduler, client = make_scheduler(
            {'observation': {'done': True, 'eligible': True}},
            spec=spec, moment=saturday_noon)
        period = scheduler.period_key()
        scheduler.data['attempts']['a1'] = {period: {
            'state': 'completed', 'count': 1,
            'finished_at': '2027-01-02T08:06:00+08:00'}}
        scheduler.tick()
        self.assertEqual(client.performed, 1)
        # Finished inside the window now: no second reopening.
        scheduler.tick()
        self.assertEqual(client.performed, 1)

    def test_second_run_window_respects_gate_and_weekday(self):
        spec = {**SPEC, 'repeatable': True,
                'second_run': {'weekdays': (5,), 'time': '12:00',
                               'setting': 'auto_redeem'},
                'extra_settings': {'auto_redeem': ('bool', False, '自动抽奖')}}
        for moment in (datetime(2027, 1, 2, 12, 1, tzinfo=SHANGHAI),
                       datetime(2027, 1, 3, 12, 1, tzinfo=SHANGHAI)):
            scheduler, client = make_scheduler(
                {'observation': {'done': True, 'eligible': True}},
                spec=spec, moment=moment)
            scheduler.data['attempts']['a1'] = {scheduler.period_key(): {
                'state': 'completed', 'count': 1,
                'finished_at': moment.replace(hour=8).isoformat()}}
            scheduler.tick()
            self.assertEqual(client.performed, 0)

    def _seed_poisoned(self, scheduler, *middle):
        # Old-version chain: a definite failure kept submitted=True, the
        # next click was blocked and rewritten as a true uncertain.
        period = scheduler.period_key()
        scheduler._record('a1', period, 'running', '已提交，正在接收官方结果。',
                          submitted=True, uncertain=True, counted=True)
        scheduler._record('a1', period, 'failed', '插件不存在',
                          code='FAILED', submitted=True)
        for state, message, code in middle:
            scheduler._record('a1', period, state, message, code=code,
                              uncertain=True, submitted=True)
        scheduler._record('a1', period, 'uncertain', UNCERTAIN_BLOCK_MESSAGE,
                          uncertain=True, submitted=True)
        return period

    def test_poisoned_uncertain_heals_and_submits_on_same_click(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}})
        self._seed_poisoned(scheduler)
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 1)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'completed')
        self.assertFalse(row['attempt']['uncertain'])
        self.assertFalse(row['attempt']['submitted'])
        messages = [entry['message'] for entry in row['records']]
        # History is kept, with the heal explained in the log.
        self.assertIn('插件不存在', messages)
        self.assertIn(UNCERTAIN_BLOCK_MESSAGE, messages)
        self.assertTrue(any(message.startswith('已自愈') for message in messages))

    def test_poisoned_uncertain_heals_on_refresh_and_tick(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True, 'summary': '待做'}})
        self._seed_poisoned(scheduler)
        # A refresh while poisoned only carries the flag over (empty
        # code); it must not make the chain unprovable.
        scheduler._record('a1', scheduler.period_key(), 'uncertain', '待做',
                          uncertain=True, submitted=True)
        scheduler.run('a1', 'refresh')
        self.assertEqual(client.performed, 0)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'ready')
        self.assertFalse(row['attempt']['uncertain'])
        self.assertFalse(row['attempt']['submitted'])

        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}})
        self._seed_poisoned(scheduler)
        scheduler.tick()
        self.assertEqual(client.performed, 1)

    def test_genuine_uncertain_after_failure_never_heals(self):
        # Mixed history: definite failure, then a real uncertain result.
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}})
        self._seed_poisoned(
            scheduler, ('uncertain', '请求中断', 'RESULT_UNCERTAIN'))
        scheduler.run('a1', 'action')
        scheduler.tick()
        self.assertEqual(client.performed, 0)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'uncertain')
        self.assertTrue(row['attempt']['uncertain'])
        self.assertTrue(row['attempt']['submitted'])

    def test_unprovable_uncertain_history_never_heals(self):
        # No history at all, block record without a definite failure,
        # and a running intent left unresolved after the failure.
        for seed in ('none', 'block-only', 'running-tail'):
            with self.subTest(seed=seed):
                scheduler, client = make_scheduler(
                    {'observation': {'done': False, 'eligible': True}})
                period = scheduler.period_key()
                if seed == 'none':
                    scheduler.data['attempts']['a1'] = {period: {
                        'state': 'uncertain', 'message': UNCERTAIN_BLOCK_MESSAGE,
                        'code': '', 'uncertain': True, 'submitted': True,
                        'count': 1}}
                elif seed == 'block-only':
                    scheduler._record('a1', period, 'uncertain',
                                      UNCERTAIN_BLOCK_MESSAGE,
                                      uncertain=True, submitted=True)
                else:
                    self._seed_poisoned(
                        scheduler,
                        ('running', '已提交，正在接收官方结果。', ''))
                scheduler.run('a1', 'action')
                self.assertEqual(client.performed, 0)
                row = scheduler.status()['accounts'][0]
                self.assertTrue(row['attempt']['uncertain'])

    def test_previous_period_uncertain_does_not_block_heal(self):
        # Records have no period field; the window is cut by timestamp,
        # so last period's genuine uncertain cannot poison this period.
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True}})
        scheduler.data['records']['a1'] = [{
            'at': '2026-12-29T09:00:00+08:00', 'state': 'uncertain',
            'message': '请求中断', 'code': 'RESULT_UNCERTAIN'}]
        self._seed_poisoned(scheduler)
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 1)

    def test_ineligible_blocks_auto_for_the_day(self):
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': False, 'summary': '无资格'}})
        scheduler.tick()
        scheduler.tick()
        self.assertEqual(client.performed, 0)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'ineligible')

    def test_settings_validation(self):
        scheduler, _client = make_scheduler({'observation': {'done': True}})
        with self.assertRaises(ActivityError):
            scheduler.update_settings({'enabled': True, 'start_time': '25:00',
                                       'auto_redeem': False})
        result = scheduler.update_settings({'enabled': False, 'start_time': '07:30',
                                            'auto_redeem': True})
        self.assertFalse(result['settings']['enabled'])

    def test_default_disabled_activities(self):
        app = Flask(__name__)
        control = FeatureControl(app)
        control.register('rate-gift', '评价有礼', '/rate-gift', ('/rate-gift',))
        control.register('ai-seed', 'AI豆苗', '/ai-seed', ('/ai-seed',))
        self.assertFalse(control.enabled('rate-gift'))
        self.assertTrue(control.enabled('ai-seed'))
        control.set_enabled('rate-gift', True)
        self.assertTrue(control.enabled('rate-gift'))


    def test_account_selection_narrows_auto_only(self):
        client = FakeClient(
            {'observation': {'done': False, 'eligible': True, 'summary': '待做'}})
        accounts = [
            {'id': 'a1', 'name': '号1', 'phone_masked': '185****2237',
             'status': 'active'},
            {'id': 'a2', 'name': '号2', 'phone_masked': '186****0591',
             'status': 'active'}]
        scheduler = ActivityScheduler(
            SPEC, lambda _id: {'phone': '18500002237', 'cookie': 'JSESSIONID=x'},
            lambda: accounts, storage=MemoryStorage(),
            client_factory=lambda _ctx: client,
            now=lambda: datetime(2026, 12, 30, 9, 0, tzinfo=SHANGHAI),
            executor=InlineExecutor())
        # Default: every valid account is covered, no selection needed.
        self.assertEqual(scheduler.status()['account_selection'], [])
        with self.assertRaises(ActivityError):
            scheduler.set_account_selection(['missing'])
        scheduler.set_account_selection(['a2'])
        scheduler.tick()
        # Only the selected account auto-ran.
        self.assertEqual(client.performed, 1)
        self.assertIn('a2', scheduler.data['records'])
        self.assertNotIn('a1', scheduler.data['records'])
        # Manual runs are not narrowed by the selection.
        scheduler.run('a1', 'action')
        self.assertEqual(client.performed, 2)
        # Clearing restores all-accounts coverage.
        scheduler.set_account_selection([])
        self.assertEqual(scheduler.status()['account_selection'], [])

    def test_login_required_connect_failure_blocks_day_without_log_flood(self):
        error = ActivityError('共享 APP 登录已被官方判定失效，请在账号管理重新登录。',
                              'APP_LOGIN_REQUIRED', 401)
        scheduler, client = make_scheduler(
            {'observation': {'done': False, 'eligible': True},
             'connect_error': error})
        for _ in range(5):
            scheduler.tick()
        # One automatic attempt, one log line — not one per scheduler tick.
        self.assertEqual(client.connects, 1)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'login_required')
        self.assertEqual(len(scheduler.data['records']['a1']), 1)
        # A restored login clears the block and catches up the same day.
        client.behaviour.pop('connect_error')
        scheduler.login_restored('a1')
        scheduler.tick()
        self.assertEqual(client.performed, 1)

    def test_waiting_for_daily_credential_preparation_retries_with_backoff(self):
        error = ActivityError('等待每日凭据准备时间，或打开星动日页面后获取活动凭据。',
                              'CAMPAIGN_LOGIN_PENDING', 409)
        behaviour = {'observation': {'done': False, 'eligible': True},
                     'connect_error': error}
        client = FakeClient(behaviour)
        clock = {'now': datetime(2026, 12, 30, 8, 15, tzinfo=SHANGHAI)}
        scheduler = ActivityScheduler(
            SPEC, lambda _id: {'phone': '18500002237', 'cookie': 'JSESSIONID=x'},
            lambda: [{'id': 'a1', 'name': '号1', 'phone_masked': '185****2237',
                      'status': 'active'}],
            storage=MemoryStorage(), client_factory=lambda _ctx: client,
            now=lambda: clock['now'], executor=InlineExecutor())
        scheduler.tick()
        scheduler.tick()
        self.assertEqual(client.connects, 1)
        row = scheduler.status()['accounts'][0]
        self.assertEqual(row['attempt']['state'], 'waiting')
        self.assertEqual(row['attempt'].get('count', 0), 0)
        # After the preparation window the same day still catches up.
        behaviour.pop('connect_error')
        clock['now'] += timedelta(minutes=31)
        scheduler.tick()
        self.assertEqual(client.performed, 1)

if __name__ == '__main__':
    unittest.main()
