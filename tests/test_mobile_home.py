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
