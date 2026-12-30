"""Region scoping: aliases, manual override, scheduler auto-skip."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
import unittest

from activities.activity_common.base import ActivityError, ActivityScheduler
from activities.activity_common.region import account_region, region_applicable
from recharge.cmcc import SHANGHAI

SPEC = {'id': 'bj-demo', 'title': '北京示例', 'period': 'day',
        'auto_kind': 'action', 'actions': {'action': '执行'},
        'default_enabled': True, 'start_time': '08:00',
        'region': {'label': '北京移动', 'provinces': ('911',)}}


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
    def __init__(self):
        self.performed = []

    @contextmanager
    def connect(self):
        yield self

    def observe(self):
        return {'done': False, 'eligible': True, 'summary': '待做'}

    def perform(self, kind, payload, before_submit):
        self.performed.append(kind)
        before_submit()
        return {'done': True, 'message': '完成', 'prizes': []}


def make(accounts, spec=SPEC):
    client = FakeClient()
    scheduler = ActivityScheduler(
        spec, lambda _id: {'phone': '18500002237', 'cookie': 'JSESSIONID=x'},
        lambda: accounts, storage=MemoryStorage(),
        client_factory=lambda _ctx: client,
        now=lambda: datetime(2026, 12, 30, 9, 0, tzinfo=SHANGHAI),
        executor=InlineExecutor())
    return scheduler, client


def account(login_id, province='', city=''):
    return {'id': login_id, 'name': login_id, 'phone_masked': '185****2237',
            'status': 'active', 'province_code': province, 'city_code': city}


class RegionTests(unittest.TestCase):
    def test_aliases_canonicalise(self):
        for code in ('911', '100', '010'):
            region = account_region(account('a', code))
            self.assertEqual(region['province_code'], '911')
            self.assertTrue(region_applicable(SPEC['region'], region))
        for code in ('240', '241', '211'):
            self.assertEqual(account_region(account('a', code))['name'], '辽宁移动')

    def test_city_scope(self):
        spec = {'label': '漳州移动', 'provinces': ('591',), 'cities': ('596',)}
        self.assertTrue(region_applicable(
            spec, account_region(account('a', '591', '0596'))))
        self.assertFalse(region_applicable(
            spec, account_region(account('a', '591', '0591'))))
        self.assertIsNone(region_applicable(
            spec, account_region(account('a', '591', ''))))

    def test_tick_skips_mismatch_and_unknown(self):
        accounts = [account('bj', '911'), account('fj', '591'), account('unk')]
        scheduler, client = make(accounts)
        scheduler.tick()
        self.assertEqual(client.performed, ['action'])
        rows = {row['id']: row for row in scheduler.status()['accounts']}
        self.assertTrue(rows['bj']['region']['applicable'])
        self.assertFalse(rows['fj']['region']['applicable'])
        self.assertIsNone(rows['unk']['region']['applicable'])

    def test_manual_region_enables_unknown_account(self):
        scheduler, client = make([account('unk')])
        scheduler.tick()
        self.assertEqual(client.performed, [])
        scheduler.set_region('unk', '911')
        scheduler.tick()
        self.assertEqual(client.performed, ['action'])
        with self.assertRaises(ActivityError):
            scheduler.set_region('unk', '999')

    def test_manual_run_blocked_for_mismatch(self):
        scheduler, client = make([account('fj', '591')])
        with self.assertRaises(ActivityError) as caught:
            scheduler.run('fj', 'action')
        self.assertEqual(caught.exception.code, 'REGION_MISMATCH')
        self.assertEqual(client.performed, [])


if __name__ == '__main__':
    unittest.main()
