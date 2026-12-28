"""统一短信登录整合测试：全部 mock，不向中国移动发真实请求。"""
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace_test_support import create_app
from workspace.accounts.cmcc12 import (
    Cmcc12LoginSession, UnifiedLoginSession, cmcc12_refresh, configure,
    device_pool_status,
)
from workspace.accounts.cmcc12 import cmcc_app2
from workspace.accounts.login import AppLoginError
from workspace.accounts.pool import UnifiedLogins

COOKIE = 'JSESSIONID=demo-jsid; UID=demo-uid; Comment=SessionServer-unity; Path=/;HTTPOnly; ticketID=POD9; Secure'


def fake_transport_factory(log):
    def transport(action, phone, *rest):
        log.append((action, phone, rest[-1].get('xk') if rest and isinstance(rest[-1], dict) else None))
        if action == 'send_code':
            return {'ok': True, 'retCode': '000000'}
        return {'ok': True, 'retCode': '000000', 'app_token': COOKIE,
                'rsp_body': {'provinceCode': '851', 'cityCode': '0852',
                             'carrierOperator': '002', 'refreshToken': 'rt-demo',
                             'validityTerm': '7200'}}
    return transport


class Cmcc12AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        configure(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_send_login_maps_to_shared_credentials(self):
        log = []
        flow = Cmcc12LoginSession(transport=fake_transport_factory(log),
                                  profile_resolver=lambda p, c: {})
        status = flow.send_sms('13800000001')
        self.assertNotIn('login_method', status)
        self.assertNotIn('device', status)
        self.assertTrue(status['sms_request_id'])
        cookie = flow.login('13800000001', '123456')
        self.assertEqual(cookie, COOKIE)
        self.assertEqual(flow.user_info['provinceCode'], '851')
        self.assertEqual(flow.user_info['cityCode'], '0852')
        context = flow.export_context()
        self.assertEqual(context['login_method'], 'cmcc12')
        self.assertEqual(context['refreshToken'], 'rt-demo')
        self.assertTrue(context['cmcc12']['identity']['xk'])
        # 发码与登录同身份
        self.assertEqual(log[0][2], log[1][2])
        # 映射进共享账号池后消费接口一致
        pool = UnifiedLogins()
        saved = pool.remember('13800000001', cookie, flow.user_info, 'lingxi-token',
                              app_context=context)
        creds = pool.credentials(saved.id)
        self.assertEqual(creds['cookie'], COOKIE)
        self.assertEqual(creds['profile']['provinceCode'], '851')
        self.assertNotIn('login_method', saved.public())
        self.assertNotIn('demo-jsid', str(saved.public()))

    def test_login_error_hint_and_code_not_stored(self):
        def transport(action, phone, *rest):
            if action == 'send_code':
                return {'ok': True, 'retCode': '000000'}
            return {'ok': False, 'retCode': '213010', 'app_token': '',
                    'attempts': [{'retCode': '213010'}]}
        flow = Cmcc12LoginSession(transport=transport)
        flow.send_sms('13800000002')
        with self.assertRaises(AppLoginError) as ctx:
            flow.login('13800000002', '000000')
        self.assertIn('验证码不正确', str(ctx.exception))
        self.assertEqual(ctx.exception.code, '213010')

    def test_send_quota_hint(self):
        flow = Cmcc12LoginSession(
            transport=lambda *a: {'ok': False, 'retCode': '223027'})
        with self.assertRaises(AppLoginError) as ctx:
            flow.send_sms('13800000003')
        self.assertIn('配额', str(ctx.exception))

    def test_concurrent_phones_isolated(self):
        logs = {'13800000004': [], '13800000005': []}
        flows = {}
        errors = []

        def run(phone):
            try:
                flow = Cmcc12LoginSession(
                    transport=fake_transport_factory(logs[phone]),
                    profile_resolver=lambda p, c: {})
                flow.send_sms(phone)
                flow.login(phone, '123456')
                flows[phone] = flow
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [threading.Thread(target=run, args=(p,)) for p in logs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        for phone, flow in flows.items():
            self.assertEqual(flow.phone, phone)
            self.assertTrue(flow.app_authenticated)

    def test_identity_files_in_data_dir_private(self):
        status = device_pool_status()
        data_dir = Path(self.tmp.name) / 'cmcc12'
        self.assertNotIn('data_dir', status)  # 不向前端泄漏本地路径
        self.assertTrue((data_dir / 'cmcc_server_device.json').exists())
        mode = stat.S_IMODE(os.stat(data_dir / 'cmcc_server_device.json').st_mode)
        self.assertEqual(mode, 0o600)
        # 对外池视图不含完整 xk
        self.assertNotIn('_xk_full', str(status['pool']))
        current_xk = cmcc_app2.load_identity()['xk']
        self.assertNotIn(current_xk, str(status))

    def test_cmcc12_refresh_autologin(self):
        snapshot = {'phone': '13800000006', 'cookie': 'JSESSIONID=old',
                    'profile': {'provinceCode': '851'},
                    'app_context': {'login_method': 'cmcc12',
                                    'cmcc12': {'identity': {'xk': 'x' * 72}}}}
        renewed = cmcc12_refresh(
            snapshot, transport=lambda a, p, i: COOKIE)
        self.assertEqual(renewed['cookie'], COOKIE)
        self.assertEqual(renewed['app_context']['login_method'], 'cmcc12')


class Cmcc12RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(database_path=str(Path(self.tmp.name) / 'accounts.sqlite3'))
        self.app.testing = True
        self.http = self.app.test_client()
        self.http.get('/')

    def tearDown(self):
        self.tmp.cleanup()

    def test_unified_login_maps_account_without_method_exposure(self):
        with patch.object(cmcc_app2, 'send_code',
                          return_value={'ok': True, 'retCode': '000000'}) as send, \
             patch.object(cmcc_app2, 'login',
                          return_value={'ok': True, 'retCode': '000000',
                                        'app_token': COOKIE,
                                        'rsp_body': {'provinceCode': '851',
                                                     'cityCode': '0852'}}), \
             patch('app.exchange_cookie', return_value='lingxi-token'), \
             patch('app.verify_token'):
            # login_method=None 为测试哨兵：走统一入口，不注入单通道
            resp = self.http.post('/api/logins/sms',
                                  json={'phone': '13800000007',
                                        'login_method': None})
            self.assertEqual(resp.status_code, 200, resp.data)
            self.assertNotIn('login_method', resp.json)
            send.assert_called_once()
            resp = self.http.post('/api/logins/login',
                                  json={'phone': '13800000007', 'code': '123456',
                                        'login_method': None, 'name': '常用号'})
            self.assertEqual(resp.status_code, 200, resp.data)
            self.assertNotIn('login_method', resp.json['account'])
            self.assertNotIn(b'demo-jsid', resp.data)
            accounts = self.http.get('/api/logins').json['accounts']
            self.assertEqual(len(accounts), 1)
            self.assertNotIn('login_method', accounts[0])

    def test_device_pool_api_no_full_xk(self):
        resp = self.http.get('/api/device-pool')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('current', resp.json)
        self.assertNotIn('_xk_full', resp.data.decode())
        self.assertNotIn(cmcc_app2.load_identity()['xk'], resp.data.decode())

    def test_accounts_page_unified_login_and_device_panel(self):
        # 全部收进账号管理一页：统一登录 + 页签区（导入/执行调用/
        # 会话信息/设备身份/工具）；平台管理无设备身份，旧入口重定向。
        with patch.dict(os.environ, {'LINGXI_UI_LEGACY_ROUTES': '*'}):
            resp = self.http.get('/accounts')
            platforms = self.http.get('/platforms')
            tools_page = self.http.get('/account-tools')
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode()
        self.assertIn('短信验证码', html)
        for label in ('导入账号', '执行调用', '会话信息', '设备身份', '工具'):
            self.assertIn(label, html)
        self.assertIn('data-account-tab="device"', html)
        self.assertNotIn('login-method', html)
        self.assertNotIn('cmcc12', html)
        self.assertNotIn('原工作站登录', html)
        self.assertNotIn('登录方式', html)
        self.assertEqual(platforms.status_code, 200)
        self.assertNotIn('设备身份', platforms.data.decode())
        self.assertEqual(tools_page.status_code, 302)
        self.assertIn('/accounts?tab=run', tools_page.headers.get('Location', ''))


class _FakeFallbackSession:
    """备用通道假会话：记录发码/登录，产出工作站格式凭据。"""

    def __init__(self, log):
        self.log = log
        self.phone = ''
        self.cookie = ''
        self.user_info = {'provinceCode': '851', 'cityCode': '0852'}
        self.device_id = 'fallback-device'
        self.sms_sent_at = 0
        self.sms_request_id = ''
        self.app_authenticated = False
        self.slider_required = False
        self.slider_challenge_id = ''

    def send_sms(self, phone):
        import time as _time
        self.log.append(('fallback_send', phone))
        self.phone = phone
        self.sms_sent_at = _time.monotonic()
        self.sms_request_id = 'fallback-req'
        return self.sms_status()

    def sms_status(self, *, reused=False):
        return {'sent': True, 'phone_masked': self.phone[:3] + '****' + self.phone[-4:],
                'sms_request_id': self.sms_request_id, 'sms_reused': reused,
                'slider_required': False, 'challenge': None,
                'app_login_complete': self.app_authenticated,
                'retry_after': 60, 'expires_in': 600}

    def slider_challenge(self):
        return None

    def login(self, phone, code, *, risk_token='', challenge_id=''):
        self.log.append(('fallback_login', phone, code))
        self.cookie = COOKIE
        self.app_authenticated = True
        return self.cookie

    def export_context(self):
        return {'device_id': self.device_id, 'xk': 'ws-xk',
                'refreshToken': 'rt-fallback', 'validityTerm': '7200',
                'refreshed_at': 0}


class UnifiedLoginTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        configure(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_send_failure_falls_back_and_login_uses_fallback(self):
        log = []
        primary = Cmcc12LoginSession(
            transport=lambda *a: {'ok': False, 'retCode': '223027'})
        flow = UnifiedLoginSession(
            primary=primary,
            fallback_factory=lambda: _FakeFallbackSession(log))
        status = flow.send_sms('13800000011')
        self.assertNotIn('login_method', status)
        self.assertEqual(log, [('fallback_send', '13800000011')])
        cookie = flow.login('13800000011', '123456')
        self.assertEqual(cookie, COOKIE)
        self.assertEqual(log[-1], ('fallback_login', '13800000011', '123456'))
        # 内部仍记录实际通道供会话维护，对外不暴露
        self.assertEqual(flow.export_context()['login_method'], 'workspace')

    def test_primary_success_no_fallback(self):
        log = []
        primary = Cmcc12LoginSession(
            transport=fake_transport_factory([]),
            profile_resolver=lambda p, c: {})
        flow = UnifiedLoginSession(
            primary=primary,
            fallback_factory=lambda: _FakeFallbackSession(log))
        flow.send_sms('13800000012')
        self.assertEqual(flow.login('13800000012', '123456'), COOKIE)
        self.assertEqual(log, [])
        self.assertEqual(flow.export_context()['login_method'], 'cmcc12')

    def test_login_failure_non_code_prompts_resend_without_auto_sms(self):
        log = []

        def transport(action, phone, *rest):
            if action == 'send_code':
                return {'ok': True, 'retCode': '000000'}
            return {'ok': False, 'retCode': '310000', 'app_token': '',
                    'attempts': [{'retCode': '310000'}]}

        flow = UnifiedLoginSession(
            primary=Cmcc12LoginSession(transport=transport),
            fallback_factory=lambda: _FakeFallbackSession(log))
        flow.send_sms('13800000013')
        with self.assertRaises(AppLoginError) as ctx:
            flow.login('13800000013', '123456')
        self.assertIn('重新获取验证码', str(ctx.exception))
        self.assertEqual(log, [])  # 不自动重发、不跨通道试验证码

    def test_login_code_error_no_resend_prompt_appended(self):
        def transport(action, phone, *rest):
            if action == 'send_code':
                return {'ok': True, 'retCode': '000000'}
            return {'ok': False, 'retCode': '213010', 'app_token': '',
                    'attempts': [{'retCode': '213010'}]}

        flow = UnifiedLoginSession(
            primary=Cmcc12LoginSession(transport=transport),
            fallback_factory=lambda: _FakeFallbackSession([]))
        flow.send_sms('13800000014')
        with self.assertRaises(AppLoginError) as ctx:
            flow.login('13800000014', '000000')
        self.assertIn('验证码不正确', str(ctx.exception))
        self.assertNotIn('重新获取验证码后再试', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
