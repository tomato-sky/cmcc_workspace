import copy
from datetime import datetime
from types import SimpleNamespace
import unittest

from features.checkin.beans import CheckinBeans, plan_auto_exchange, prize_face_value
from features.checkin.client import CheckinError
from recharge.cmcc import SHANGHAI

NOW = datetime(2026, 12, 30, 10, tzinfo=SHANGHAI)


def prize(pid, name, cost, state='available', category='phone'):
    return {'id': pid, 'name': name, 'cost': str(cost), 'state': state,
            'category': category, 'stock': 500}


CATALOG = [
    prize('p05', '0.5元话费券', 50),
    prize('p1', '1元话费券', 100),
    prize('p15', '1.5元话费券', 150),
    prize('p2', '2元话费券', 200),
    prize('p5', '5元话费券', 500),
    prize('bonus', '5元充值加赠券', 500),
    prize('flow', '5元流量券', 100, category='traffic'),
    prize('sold', '5元话费券', 500, state='sold_out'),
]


class MemoryStorage:
    def __init__(self):
        self.values = {}

    def load_activity_data(self, key):
        return copy.deepcopy(self.values.get(key))

    def save_activity_data(self, key, value):
        self.values[key] = copy.deepcopy(value)


class PlanTests(unittest.TestCase):
    def test_face_value(self):
        self.assertEqual(str(prize_face_value('1.5元话费券')), '1.5')
        self.assertIsNone(prize_face_value('流量包'))

    def test_top_down_order_and_exclusions(self):
        picks = plan_auto_exchange(CATALOG, '1000')
        self.assertEqual([p['id'] for p in picks], ['p5', 'p2', 'p15', 'p1'])

    def test_balance_limits_picks(self):
        picks = plan_auto_exchange(CATALOG, '160')
        self.assertEqual([p['id'] for p in picks], ['p15', 'p1'])


class PerformTests(unittest.TestCase):
    def setUp(self):
        self.storage = MemoryStorage()
        scheduler = SimpleNamespace(
            now=lambda: NOW, credentials=lambda _k: {},
            client_factory=lambda _p: None,
            accounts=lambda: [dict(id='a', status='active')],
            busy_login=lambda _k: False,
            data={'automation': {'signin_time': '08:00'}})
        self.manager = CheckinBeans(scheduler, self.storage)
        self.addCleanup(self.manager.executor.shutdown)
        self.balance = 650
        self.redeemed = []
        self.fail_ids = set()

        def fake_run(login_id, *, kind=None, item_id=None, cost=None, refresh=False):
            if kind is None:
                prizes = [dict(p, state='redeemed' if p['id'] in self.redeemed else p['state'])
                          for p in CATALOG]
                return {'balance': str(self.balance), 'prizes': prizes,
                        'server_time': '2026-12-30T10:00:00+08:00', 'pending': False}
            if item_id in self.fail_ids:
                raise CheckinError('该奖品今天已兑完。', 'PRIZE_NO_STOCK', 409)
            self.balance -= int(cost)
            self.redeemed.append(item_id)
            return {'message': '已确认兑换'}

        self.manager.run = fake_run

    def test_default_off_and_toggle_persists(self):
        self.assertFalse(self.manager.auto_exchange_status()['enabled'])
        self.assertEqual(self.manager.queue_auto_exchange(), 0)
        self.manager.update_auto_exchange(True)
        self.assertTrue(self.storage.values['checkin-auto-exchange']['enabled'])

    def test_perform_top_down_until_balance_runs_out(self):
        self.manager._perform_auto_exchange('a')
        # 650: 5元(500) -> 150 left -> 1.5元(150) -> 0
        self.assertEqual(self.redeemed, ['p5', 'p15'])
        record = self.manager.auto_exchange_status()['records']['a']
        self.assertEqual([r['id'] for r in record['exchanged']], ['p5', 'p15'])
        # second run same period: nothing left affordable, no repeats
        self.manager._perform_auto_exchange('a')
        self.assertEqual(self.redeemed, ['p5', 'p15'])

    def test_sold_out_falls_through_to_next_tier(self):
        self.fail_ids = {'p5'}
        self.manager._perform_auto_exchange('a')
        self.assertEqual(self.redeemed, ['p2', 'p15', 'p1'])

    def test_uncertain_stops_without_replay(self):
        def uncertain_run(login_id, *, kind=None, item_id=None, cost=None, refresh=False):
            if kind is None:
                return {'balance': '650', 'prizes': CATALOG,
                        'server_time': '2026-12-30T10:00:00+08:00', 'pending': False}
            raise CheckinError('结果待核实', 'RESULT_UNCERTAIN', 409, uncertain=True)
        self.manager.run = uncertain_run
        self.manager._perform_auto_exchange('a')
        record = self.manager.auto_exchange_status()['records']['a']
        self.assertIn('待核实', record['message'])
        self.assertEqual(record['exchanged'], [])


if __name__ == '__main__':
    unittest.main()
