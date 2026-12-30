import unittest
from types import SimpleNamespace

from activities.activity_common.base import ActivityError
from activities.activity_common.region import account_region, region_applicable
from activities.jx_netage_pet.client import SPEC, make_client


class JxNetagePetTests(unittest.TestCase):
    def test_spec_is_jiangxi_only_and_opt_in(self):
        self.assertEqual(SPEC['id'], 'jx-netage-pet')
        self.assertEqual(SPEC['region'],
                         {'label': '江西移动', 'provinces': ('791',)})
        self.assertFalse(SPEC['default_enabled'])
        self.assertIn('entry_url', SPEC['extra_settings'])

    def test_region_scoping(self):
        jiangxi = account_region({'province_code': '791', 'city_code': ''})
        self.assertEqual(jiangxi['name'], '江西移动')
        self.assertIs(region_applicable(SPEC['region'], jiangxi), True)
        henan = account_region({'province_code': '371', 'city_code': ''})
        self.assertIs(region_applicable(SPEC['region'], henan), False)
        unknown = account_region({'province_code': '', 'city_code': ''})
        self.assertIsNone(region_applicable(SPEC['region'], unknown))

    def test_unconfigured_entry_reports_blocker(self):
        client = make_client(SimpleNamespace(settings={'entry_url': ''}))
        with self.assertRaises(ActivityError) as caught:
            with client.connect():
                pass
        self.assertEqual(caught.exception.code, 'ENTRY_NOT_CONFIGURED')


if __name__ == '__main__':
    unittest.main()
