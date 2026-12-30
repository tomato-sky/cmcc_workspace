"""移动端首页：页面/静态/聚合 API 只读本地状态，不触发官方查询。"""
from pathlib import Path
import tempfile
import unittest

from workspace_test_support import create_app


class MobileHomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        root = Path(cls.tempdir.name)
        cls.app = create_app(database_path=root / 'accounts.sqlite3',
                             enable_recharge=True,
                             recharge_data_dir=root / 'recharge')
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    def test_mobile_page_and_assets_render(self):
        page = self.client.get('/mobile')
        self.assertEqual(page.status_code, 200)
        body = page.get_data(as_text=True)
        for label in ('总览', '号码', '权益', '额度', '账户', '执行日志', '本月收益'):
            self.assertIn(label, body)
        for asset in ('/static/mobile-home.css', '/static/mobile-home.js'):
            response = self.client.get(asset)
            self.assertEqual(response.status_code, 200)
            response.close()

    def test_mobile_overview_aggregates_local_state(self):
        response = self.client.get('/api/mobile/overview')
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data['stats']['features_total'], len(data['features']))
        self.assertGreaterEqual(data['stats']['features_total'], 56)
        self.assertEqual(data['stats']['accounts_total'], len(data['accounts']))
        self.assertIn('by_category', data['ledger'])
        self.assertIsInstance(data['logs'], list)
        # 聚合接口不得泄露完整手机号
        for account in data['accounts']:
            self.assertIn('****', account['phone_masked'])


if __name__ == '__main__':
    unittest.main()


class MobileSchedulingTests(unittest.TestCase):
    """开关真能改模块启用/自动状态，执行号码真能收窄调度。"""

    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        root = Path(cls.tempdir.name)
        cls.app = create_app(database_path=root / 'accounts.sqlite3',
                             enable_recharge=True,
                             recharge_data_dir=root / 'recharge')
        cls.client = cls.app.test_client()
        cls.csrf = cls.client.get('/api/csrf').get_json()['csrf_token']

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    def post(self, path, payload):
        return self.client.post(path, json=payload,
                                headers={'X-CSRF-Token': self.csrf})

    def overview_feature(self, feature_id):
        data = self.client.get('/api/mobile/overview').get_json()
        return next(f for f in data['features'] if f['id'] == feature_id), data

    def test_overview_enriches_category_auto_and_notify(self):
        feature, data = self.overview_feature('jx-netage-pet')
        self.assertEqual(feature['category'], '江西移动')
        self.assertFalse(feature['auto']['enabled'])  # 入口未配置默认不自动
        self.assertEqual(feature['account_selection'], [])
        wuyou, _ = self.overview_feature('wuyou-signin')
        self.assertIn('auto', wuyou)
        self.assertIn('categories', data)
        self.assertIn('notify', data)
        self.assertGreaterEqual(data['stats']['features_total'], 59)

    def test_auto_toggle_changes_scheduler_setting(self):
        response = self.post('/api/mobile/features/coupon-39/auto',
                             {'enabled': True})
        self.assertEqual(response.status_code, 200)
        feature, _ = self.overview_feature('coupon-39')
        self.assertTrue(feature['auto']['enabled'])
        status = self.client.get('/api/coupon-39/status').get_json()
        self.assertTrue(status['settings']['enabled'])
        self.post('/api/mobile/features/coupon-39/auto', {'enabled': False})
        feature, _ = self.overview_feature('coupon-39')
        self.assertFalse(feature['auto']['enabled'])

    def test_auto_toggle_rejects_builtin_without_scheduler(self):
        response = self.post('/api/mobile/features/checkin/auto',
                             {'enabled': True})
        self.assertEqual(response.status_code, 409)

    def test_feature_toggle_changes_enabled_state(self):
        response = self.post('/api/features/wuyou-signin', {'enabled': False})
        self.assertEqual(response.status_code, 200)
        feature, _ = self.overview_feature('wuyou-signin')
        self.assertFalse(feature['enabled'])
        self.post('/api/features/wuyou-signin', {'enabled': True})
        feature, _ = self.overview_feature('wuyou-signin')
        self.assertTrue(feature['enabled'])

    def test_auto_hosting_bulk_toggles_and_skips_disabled(self):
        self.post('/api/features/wuyou-signin', {'enabled': False})
        response = self.post('/api/mobile/auto-hosting', {'enabled': True})
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertGreater(body['changed'], 0)
        self.assertGreaterEqual(body['skipped'], 1)
        wuyou, data = self.overview_feature('wuyou-signin')
        self.assertFalse(wuyou['auto']['enabled'])  # 已关闭模块不被擅自托管
        self.assertGreater(data['stats']['auto_enabled'], 0)
        response = self.post('/api/mobile/auto-hosting', {'enabled': False})
        self.assertEqual(response.status_code, 200)
        _, data = self.overview_feature('wuyou-signin')
        self.assertEqual(data['stats']['auto_enabled'], 0)
        self.post('/api/features/wuyou-signin', {'enabled': True})

    def test_account_selection_api_validates_and_persists(self):
        response = self.post('/api/coupon-39/accounts', {'ids': ['nope']})
        self.assertEqual(response.status_code, 400)
        response = self.post('/api/coupon-39/accounts', {'ids': []})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['account_selection'], [])
        status = self.client.get('/api/coupon-39/status').get_json()
        self.assertEqual(status['account_selection'], [])
