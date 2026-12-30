"""Regression: /daily-call must not 500 (missing template / legacy data)."""
from copy import deepcopy
from pathlib import Path
import unittest

from flask import Flask

from activities.daily_call.plugin import register
from workspace.accounts.credentials import CredentialCache
from workspace.ui_assets import ROUTES


class MemoryStorage:
    def __init__(self, value):
        self.value = value

    def load_activity_data(self, _key):
        return deepcopy(self.value)

    def save_activity_data(self, _key, value):
        self.value = deepcopy(value)


def make_app(storage=None, accounts=lambda: []):
    root = Path(__file__).resolve().parents[3]
    app = Flask(__name__, template_folder=str(root / 'templates'))
    app.extensions['credential_cache'] = CredentialCache(None)
    register(app, lambda _id: None, accounts, storage)
    return app


class DailyCallPageTests(unittest.TestCase):
    def test_page_and_static_assets_render(self):
        client = make_app().test_client()
        page = client.get('/daily-call')
        self.assertEqual(page.status_code, 200)
        self.assertIn('APP打电话领话费', page.get_data(as_text=True))
        for asset in ('daily-call.js', 'daily-call.css'):
            self.assertEqual(
                client.get(f'/activities/daily-call/static/{asset}').status_code, 200)
        self.assertEqual(client.get('/api/daily-call/status').status_code, 200)
        self.assertEqual(client.get('/api/daily-call/meta').status_code, 200)

    def test_react_route_registered(self):
        # render_ui_page('daily-call', ...) must not KeyError when UI routes
        # are enabled through the environment.
        self.assertEqual(ROUTES['daily-call'], 'src/entries/daily-call.tsx')

    def test_legacy_saved_data_does_not_break_page_or_status(self):
        legacy = {
            'settings': {'enabled': True},                 # missing newer keys
            'campaign': {'title': '旧版'},                  # missing start/end
            'observations': {'a1': {'date': '2026-12-30', 'signed': True}},
            'attempts': {'a1': {'2026-12-30': 'bad-shape'}},
            'records': {'a1': [{'state': 'signed', 'message': 'ok'}]},
            'pages': {'a1': {'months': {}}},
        }
        accounts = lambda: [{'id': 'a1', 'name': '号1',
                             'phone_masked': '185****2237', 'status': 'active'}]
        client = make_app(MemoryStorage(legacy), accounts).test_client()
        self.assertEqual(client.get('/daily-call').status_code, 200)
        status = client.get('/api/daily-call/status')
        self.assertEqual(status.status_code, 200)
        payload = status.get_json()
        self.assertEqual(payload['settings']['start_time'], '00:00:01')
        self.assertIn('end_at', payload['campaign'])
        self.assertEqual(client.get('/api/daily-call/meta').status_code, 200)


if __name__ == '__main__':
    unittest.main()
