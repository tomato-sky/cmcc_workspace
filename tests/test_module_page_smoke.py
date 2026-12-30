"""全模块页面冒烟：每个活动 manifest 的 home 与核心功能页都不能 500。

背景：lingxi-auto 因缺模板/静态且 React 路由未接线在 NAS 上打开即
Internal Server Error 500，而单模块测试没覆盖到页面路由。这里用真实
create_app 枚举全部活动页 + 核心页，并校验页面引用的静态资源可达、
各活动 status 接口不 500（地区限定等 423 业务状态不算失败）。
"""
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from workspace_test_support import create_app

ROOT = Path(__file__).resolve().parents[1]
CORE_PAGES = (
    '/', '/accounts', '/bills', '/information', '/checkin', '/coupons',
    '/lingxi', '/lingxi/tasks', '/mobile', '/member-benefits', '/mobile-rights',
    '/monthly-coupon', '/net-age', '/platforms', '/star-day', '/access',
)
REDIRECT_PAGES = ('/recharge', '/account-tools')


def activity_homes():
    homes = []
    for manifest in sorted((ROOT / 'activities').glob('*/manifest.json')):
        data = json.loads(manifest.read_text('utf-8'))
        homes.append((data['id'], data['home']))
    return homes


class ModulePageSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tempdir = tempfile.TemporaryDirectory()
        root = Path(cls.tempdir.name)
        cls.app = create_app(
            database_path=root / 'accounts.sqlite3',
            enable_recharge=True,
            recharge_data_dir=root / 'recharge',
        )
        cls.client = cls.app.test_client()
        cls.homes = activity_homes()

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    def status_of(self, path):
        response = self.client.get(path)
        try:
            return response.status_code
        finally:
            response.close()

    def test_all_activity_and_core_pages_render(self):
        self.assertGreaterEqual(len(self.homes), 46)
        for activity_id, home in self.homes:
            with self.subTest(activity=activity_id, home=home):
                self.assertEqual(self.status_of(home), 200)
        for path in CORE_PAGES:
            with self.subTest(core=path):
                self.assertEqual(self.status_of(path), 200)
        for path in REDIRECT_PAGES:
            with self.subTest(redirect=path):
                self.assertLess(self.status_of(path), 400)

    def test_all_pages_render_in_legacy_mode(self):
        # 全旧模板回退（LINGXI_UI_LEGACY_ROUTES=*）也不能有页面 500，
        # 这正是 lingxi-auto 缺模板时 NAS 命中的路径。
        with patch.dict(os.environ, {'LINGXI_UI_LEGACY_ROUTES': '*'}):
            for activity_id, home in self.homes:
                with self.subTest(activity=activity_id, home=home):
                    self.assertEqual(self.status_of(home), 200)
            for path in CORE_PAGES:
                with self.subTest(core=path):
                    self.assertLess(self.status_of(path), 500)

    def test_page_static_assets_are_reachable(self):
        checked = set()
        for _activity_id, home in self.homes:
            html = self.client.get(home).get_data(as_text=True)
            for asset in re.findall(r'(?:src|href)="(/[^"]+)"', html):
                asset = asset.split('?')[0]
                if not (asset.startswith('/static/')
                        or re.match(r'/activities/[^/]+/static/', asset)):
                    continue
                if asset in checked:
                    continue
                checked.add(asset)
                with self.subTest(home=home, asset=asset):
                    self.assertEqual(self.status_of(asset), 200)
        self.assertGreater(len(checked), 50)

    def test_activity_status_endpoints_do_not_500(self):
        for activity_id, _home in self.homes:
            path = ('/api/checkin-wechat/status' if activity_id == 'wechat-checkin'
                    else f'/api/{activity_id}/status')
            with self.subTest(activity=activity_id, path=path):
                self.assertLess(self.status_of(path), 500)


if __name__ == '__main__':
    unittest.main()
