"""Regression: /lingxi-auto must not 500 (missing template / React wiring / legacy data).

根因（NAS 实测）：lingxi_auto 无 templates/static，plugin 走
render_ui_page('lingxi-auto', 'lingxi_auto.html') 时该路由未注册，
回退模板又不存在，TemplateNotFound 500；环境变量开启 React 路由时
还会 ROUTES KeyError。
"""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import os

from flask import Flask

from activities.lingxi_auto.guess_scheduler import GuessScheduler
from activities.lingxi_auto.plugin import register
from workspace.ui_assets import ROUTES, install_ui_assets, render_ui_page


class MemoryStorage:
    activity_id = 'lingxi-auto'

    def __init__(self, value):
        self.value = value

    def load_activity_data(self, _key):
        return deepcopy(self.value)

    def save_activity_data(self, _key, value):
        self.value = deepcopy(value)

    def delete_activity_data(self, _key):
        self.value = None

    def load_credentials(self, _scope, _login_id):
        return None

    def save_credentials(self, _scope, _login_id, _data):
        pass

    def delete_credentials(self, login_id=None, scope=None):
        pass


def make_app(storage=None, accounts=lambda: []):
    root = Path(__file__).resolve().parents[3]
    app = Flask(__name__, template_folder=str(root / 'templates'),
                static_folder=str(root / 'static'))
    install_ui_assets(app)
    controller = register(app, lambda _id: None, accounts, storage)
    return app, controller


class LingxiAutoPageTests(unittest.TestCase):
    def test_page_and_static_assets_render(self):
        app, _controller = make_app()
        client = app.test_client()
        page = client.get('/lingxi-auto')
        self.assertEqual(page.status_code, 200)
        self.assertIn('灵犀口令 · 猜口令 + 抢红包', page.get_data(as_text=True))
        for asset in ('lingxi-auto.js', 'lingxi-auto.css'):
            self.assertEqual(
                client.get(f'/activities/lingxi-auto/static/{asset}').status_code, 200)
        self.assertEqual(client.get('/api/lingxi-auto/status').status_code, 200)

    def test_react_route_registered_and_unknown_route_falls_back(self):
        # render_ui_page('lingxi-auto', ...) must not KeyError when UI routes
        # are enabled through the environment.
        self.assertEqual(ROUTES['lingxi-auto'], 'src/entries/lingxi-auto.tsx')
        app, _controller = make_app()
        with patch.dict(os.environ, {'LINGXI_UI_ENABLED_ROUTES': 'lingxi-auto,not-wired'}):
            with app.test_request_context('/lingxi-auto'):
                # 已接线但本地无构建产物时是 503 提示页，不是 500；
                # 未接线的路由回退自带旧模板。
                wired = render_ui_page('lingxi-auto', 'lingxi_auto.html',
                                       title='t', workspace='lingxi-auto')
                self.assertIn(wired[1] if isinstance(wired, tuple) else 200, (200, 503))
                fallback = render_ui_page('not-wired', 'lingxi_auto.html',
                                          title='t', workspace='lingxi-auto')
                self.assertIn('灵犀口令', fallback)

    def test_legacy_saved_data_does_not_break_page_or_status(self):
        legacy = {
            'settings': {'enabled': True},                 # missing newer keys
            'campaign': {'title': '旧版', 'component_id': 123},
            'saved_words': {'a1': '旧口令字符串'},
            'observations': {'a1': '旧观察字符串'},
            'records': {'a1': ['旧记录字符串', {'state': 'ok', 'message': 'done'}],
                        'a2': 'bad-shape'},
            'automatic': {'a1': 'bad-shape'},
            'pending': {}, 'prefetch': {}, 'route_tags': {},
        }
        accounts = lambda: [{'id': 'a1', 'name': '号1',
                             'phone_masked': '185****2237', 'status': 'active'}]
        app, controller = make_app(MemoryStorage(legacy), accounts)
        client = app.test_client()
        self.assertEqual(client.get('/lingxi-auto').status_code, 200)
        status = client.get('/api/lingxi-auto/status')
        self.assertEqual(status.status_code, 200)
        claim = status.get_json()['claim']
        self.assertEqual(claim['rows'][0]['saved'], None)
        self.assertEqual(claim['rows'][0]['last']['message'], 'done')
        self.assertEqual(claim['campaign']['component_id'], '')
        self.assertEqual(controller.metadata()['guess_weekdays'], [2, 4])

    def test_legacy_guess_state_file_is_normalized(self):
        cases = [
            {'settings': 'on', 'days': {}, 'log': []},
            {'settings': {'weekdays': '2,4', 'run_time': '25:99', 'enabled': 'yes'},
             'days': {'2026-12-30': {'a1': 'bad', 'a2': {'status': 'pending',
                                                          'options': 'bad', 'early': 'bad'}}},
             'log': ['bad', {'at': '2026-12-30T08:05:00', 'text': 'ok'}]},
            {'settings': {'weekdays': [2, '4', None, 2.5, True]}, 'days': ['bad'], 'log': {'a': 1}},
            ['top-level-list'],
        ]
        with tempfile.TemporaryDirectory() as folder:
            for index, value in enumerate(cases):
                path = Path(folder) / f'guess-{index}.json'
                path.write_text(json.dumps(value), 'utf-8')
                scheduler = GuessScheduler(Flask(__name__), lambda _id: None,
                                           lambda: [], state_path=path)
                settings = scheduler._settings()
                self.assertEqual(settings['weekdays'], [2, 4], value)
                self.assertEqual(settings['run_time'], '08:05', value)
                status = scheduler.status()
                self.assertEqual(status['rows'], [])
                for row in status['recent']:
                    self.assertIsInstance(row, dict)

    def test_guess_save_creates_missing_data_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'nested' / 'lingxi_auto_guess.json'
            scheduler = GuessScheduler(Flask(__name__), lambda _id: None,
                                       lambda: [], state_path=path)
            scheduler._save()
            self.assertTrue(path.is_file())
            self.assertEqual(json.loads(path.read_text('utf-8'))['settings']['run_time'], '08:05')


class EarlySessionTests(unittest.TestCase):
    def test_qualified_account_claims_at_0950_despite_normal_submit_time(self):
        from datetime import datetime
        from threading import Event
        from activities.lingxi_auto.scheduler import KoulingScheduler
        from recharge.cmcc import SHANGHAI
        scheduler = KoulingScheduler.__new__(KoulingScheduler)
        scheduler.quit = Event(); scheduler.load_error = None
        scheduler.now = lambda: datetime(2026, 12, 29, 9, 50, tzinfo=SHANGHAI)
        scheduler.accounts = lambda: [
            {'id': 'qualified', 'status': 'active'},
            {'id': 'normal', 'status': 'active'}]
        scheduler.data = {
            'settings': {'enabled': True, 'fetch_time': '09:00:00',
                         'submit_time': '09:59:50'},
            'automatic': {}, 'prefetch': {'normal': {'date': '2026-12-29', 'done': True}},
            'saved_words': {'qualified': {'date': '2026-12-29', 'word': '口令',
                                          'token_ready': True}}}
        queued = []
        scheduler.queue = lambda login_id, kind, automatic=False: queued.append((login_id, kind))
        scheduler.tick()
        self.assertEqual(queued, [('qualified', 'claim')])


if __name__ == '__main__':
    unittest.main()
