import unittest
from types import SimpleNamespace
from unittest.mock import patch

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import parse_diy_entry
from activities.activity_common.region import account_region, region_applicable
from activities.hn_wheel.client import SPEC, make_client


class HnWheelTests(unittest.TestCase):
    def test_spec_is_hunan_only_and_opt_in(self):
        self.assertEqual(SPEC['id'], 'hn-wheel')
        self.assertEqual(SPEC['region'],
                         {'label': '湖南移动', 'provinces': ('731',)})
        self.assertFalse(SPEC['default_enabled'])
        self.assertIn('entry_url', SPEC['extra_settings'])
        self.assertIn('auto_draw', SPEC['extra_settings'])

    def test_region_scoping(self):
        hunan = account_region({'province_code': '731', 'city_code': ''})
        self.assertEqual(hunan['name'], '湖南移动')
        self.assertIs(region_applicable(SPEC['region'], hunan), True)
        # Leading-zero alias form normalises to the same province.
        alias = account_region({'province_code': '0731', 'city_code': ''})
        self.assertIs(region_applicable(SPEC['region'], alias), True)
        fujian = account_region({'province_code': '591', 'city_code': ''})
        self.assertIs(region_applicable(SPEC['region'], fujian), False)
        unknown = account_region({'province_code': '', 'city_code': ''})
        self.assertIsNone(region_applicable(SPEC['region'], unknown))

    def test_unconfigured_entry_reports_blocker(self):
        client = make_client(SimpleNamespace(settings={'entry_url': ''}))
        with self.assertRaises(ActivityError) as caught:
            with client.connect():
                pass
        self.assertEqual(caught.exception.code, 'ENTRY_NOT_CONFIGURED')
        with self.assertRaises(ActivityError) as caught:
            client.observe()
        self.assertEqual(caught.exception.code, 'ENTRY_NOT_CONFIGURED')

    def test_non_diy_entry_is_not_guessed(self):
        # A provincial H5 / unknown link must not be treated as a DIY
        # entry; it stays unconfigured until the real shape is known.
        client = make_client(SimpleNamespace(
            settings={'entry_url': 'https://example.com/hunan/wheel'}))
        self.assertIsNone(client.activity_id)
        with self.assertRaises(ActivityError) as caught:
            client.perform('action', {}, lambda: None)
        self.assertEqual(caught.exception.code, 'ENTRY_NOT_CONFIGURED')

    def test_configured_diy_entry_builds_inner_client(self):
        url = 'https://wx.10086.cn/qwhdhub/diy-client/1026010101?A_C_CODE=x'
        context = SimpleNamespace(
            settings={'entry_url': url, 'auto_draw': True})
        with patch('activities.activity_common.clients.DiyActivityClient') as factory:
            client = make_client(context)
        factory.assert_called_once_with(
            context, activity_id='1026010101', entry=url, auto_draw=True)
        self.assertEqual(client.activity_id, '1026010101')
        self.assertEqual(client.entry, url)
        self.assertIs(client.inner, factory.return_value)
        # Bare activity id is accepted too.
        activity_id, entry = parse_diy_entry('1026010101')
        self.assertEqual(activity_id, '1026010101')
        self.assertTrue(entry.endswith('/diy-client/1026010101'))

    def test_prizes_tagged_as_phone_coupon_for_ledger(self):
        from workspace.ledger import classify_award
        with patch('activities.activity_common.clients.DiyActivityClient'):
            client = make_client(SimpleNamespace(
                settings={'entry_url': '1026010101'}))
        client.inner = SimpleNamespace(perform=lambda kind, payload, hook: {
            'done': True, 'message': '抽中2元券',
            'prizes': [{'name': '2元券', 'status': '已中奖'}],
            'observation': {'prizes': [{'name': '5元券'}]}})
        result = client.perform('draw', {}, lambda: None)
        self.assertEqual(result['prizes'][0]['category'], 'phone_coupon')
        self.assertEqual(
            result['observation']['prizes'][0]['category'], 'phone_coupon')
        # Even a prize name without 话费 classifies as 话费券 in ledger.
        self.assertEqual(
            classify_award('2元券', result['prizes'][0]['category']),
            'phone_coupon')


if __name__ == '__main__':
    unittest.main()
