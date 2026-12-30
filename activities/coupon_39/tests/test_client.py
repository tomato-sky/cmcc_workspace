import unittest
from unittest.mock import patch

from activities.coupon_39 import client as coupon_client
from activities.coupon_39.client import ENTRY, SPEC, make_client


class Coupon39Tests(unittest.TestCase):
    def test_spec_is_daily_and_opt_in(self):
        self.assertEqual(SPEC['id'], 'coupon-39')
        self.assertEqual(SPEC['period'], 'day')
        # Short-lived December promotion: never auto-run until the user
        # confirms with a manual run that it is still open.
        self.assertFalse(SPEC['default_enabled'])

    def test_client_targets_official_diy_activity(self):
        with patch.object(coupon_client, 'DiyActivityClient') as factory:
            make_client('context')
        factory.assert_called_once_with(
            'context', activity_id='1126123185', entry=ENTRY, auto_draw=True)
        self.assertIn('/diy-client/1126123185', ENTRY)


if __name__ == '__main__':
    unittest.main()
