import copy
import unittest
from datetime import datetime, timedelta
from decimal import Decimal

from workspace.ledger import LedgerService, classify_award
from workspace.notify import SHANGHAI

NOW = datetime(2026, 12, 30, 10, 0, tzinfo=SHANGHAI)


class MemoryStorage:
    def __init__(self):
        self.values = {}

    def load_activity_data(self, key):
        return copy.deepcopy(self.values.get(key))

    def save_activity_data(self, key, value):
        self.values[key] = copy.deepcopy(value)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.storage = MemoryStorage()
        self.now = NOW
        self.ledger = LedgerService(storage=self.storage, now=lambda: self.now)

    def test_classify(self):
        self.assertEqual(classify_award('5元话费券'), 'phone_coupon')
        self.assertEqual(classify_award('2GB流量日包券'), 'flow_day')
        self.assertEqual(classify_award('1GB流量月包'), 'flow_month')
        self.assertEqual(classify_award('500MB流量券'), 'flow_coupon')
        self.assertEqual(classify_award('签到奖励', 'beans'), 'beans')

    def test_record_dedupe_same_minute(self):
        first = self.ledger.record('13800001111', 'AI豆兑换', '5元话费券',
                                   amount=Decimal('5'), unit='元')
        again = self.ledger.record('13800001111', 'AI豆兑换', '5元话费券',
                                   amount=Decimal('5'), unit='元')
        self.assertIsNotNone(first)
        self.assertIsNone(again)
        self.now += timedelta(minutes=2)
        self.assertIsNotNone(self.ledger.record(
            '13800001111', 'AI豆兑换', '5元话费券', amount=Decimal('5'), unit='元'))

    def test_summary_totals_exclude_paid_and_mask_account(self):
        self.ledger.record('13800001111', 'AI豆兑换', '5元话费券', amount='5', unit='元')
        self.now += timedelta(minutes=1)
        self.ledger.record('13800001111', '领券中心', '0.2元话费券', amount='0.2', unit='元',
                           category='voucher')
        self.now += timedelta(minutes=1)
        self.ledger.record('13800001111', '领券中心', '5GB流量业务券', amount='5', unit='GB',
                           category='voucher', paid=True)
        self.now += timedelta(minutes=1)
        self.ledger.record('13900002222', 'AI豆任务', '查询套餐', amount='3', unit='AI豆',
                           category='beans')
        summary = self.ledger.summary()
        self.assertEqual(summary['count'], 4)
        self.assertEqual(summary['by_category']['phone_coupon']['totals'], {'元': '5'})
        self.assertEqual(summary['by_category']['voucher']['totals'], {'元': '0.2'})
        self.assertIn('138****1111', summary['by_account'])
        self.assertEqual(summary['by_account']['138****1111']['totals'], {'元': '5.2'})
        # persisted and reloadable
        reloaded = LedgerService(storage=self.storage, now=lambda: self.now)
        self.assertEqual(reloaded.summary()['count'], 4)

    def test_month_filter_and_validation(self):
        self.ledger.record('13800001111', 'AI豆兑换', '1元话费券', amount='1', unit='元')
        self.assertEqual(self.ledger.summary(month='2026-11')['count'], 0)
        with self.assertRaises(ValueError):
            self.ledger.summary(month='2026/12')


if __name__ == '__main__':
    unittest.main()
