import unittest
from types import SimpleNamespace
from unittest.mock import patch

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import parse_diy_entry
from activities.wuyou_signin.client import SPEC, make_client


class WuyouSigninTests(unittest.TestCase):
    def test_spec_is_daily_and_opt_in(self):
        self.assertEqual(SPEC['id'], 'wuyou-signin')
        self.assertEqual(SPEC['period'], 'day')
        # Official entry is not publicly documented: never auto-run
        # until the user configures it and confirms with a manual run.
        self.assertFalse(SPEC['default_enabled'])
        self.assertIn('entry_url', SPEC['extra_settings'])

    def test_parse_diy_entry(self):
        self.assertEqual(
            parse_diy_entry('https://wx.10086.cn/qwhdhub/diy-client/1126123185?A_C_CODE=x'),
            ('1126123185',
             'https://wx.10086.cn/qwhdhub/diy-client/1126123185?A_C_CODE=x'))
        self.assertEqual(parse_diy_entry('1126123185')[0], '1126123185')
        for bad in ('', 'https://example.com/diy-client/1126123185',
                    'http://wx.10086.cn/qwhdhub/diy-client/1126123185',
                    'javascript:alert(1)'):
            self.assertEqual(parse_diy_entry(bad), (None, ''))

    def test_unconfigured_entry_reports_blocker(self):
        client = make_client(SimpleNamespace(settings={}))
        with self.assertRaises(ActivityError) as caught:
            client.observe()
        self.assertEqual(caught.exception.code, 'ENTRY_NOT_CONFIGURED')

    def test_configured_entry_delegates_to_diy_client(self):
        context = SimpleNamespace(settings={
            'entry_url': 'https://wx.10086.cn/qwhdhub/diy-client/1234567890',
            'auto_draw': False})
        with patch('activities.activity_common.clients.DiyActivityClient') as factory:
            client = make_client(context)
        factory.assert_called_once_with(
            context, activity_id='1234567890',
            entry='https://wx.10086.cn/qwhdhub/diy-client/1234567890',
            auto_draw=False)
        self.assertIs(client.inner, factory.return_value)


if __name__ == '__main__':
    unittest.main()
