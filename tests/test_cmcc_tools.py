"""账号管理页内工具全量功能测试：全部 mock，不向中国移动发真实请求。"""
import json
import tempfile
import unittest
from unittest.mock import patch

from workspace_test_support import create_app
from workspace.accounts.cmcc12 import configure, tools
from workspace.accounts.cmcc12.cmcc_apptoken_sim import CRYPT, aes_cbc_encrypt
from workspace.accounts.login import AppLoginError
from workspace.accounts.pool import UnifiedLogins

COOKIE = 'JSESSIONID=demo-jsid; UID=demo-uid; Comment=SessionServer-unity; Path=/;HTTPOnly; ticketID=POD9; Secure'
XK = 'a' * 72


def envelope_body(phone='13800000009'):
    obj = {'xk': XK, 'imei': 'imei-demo', 'sb': 'apple', 'sn': 'iPhone16,1',
           'sp': '1179x2556', 'sv': '17.0', 'cv': '12.5.6', 'nt': '3',
           'xc': 'B2000', 'cid': 'c' * 64, 'ctid': 'd' * 32, 'ak': 'ak-demo',
           'tel': phone, 'prov': '371', 'city': '0375',
           'reqBody': {'pageUrl': 'CT00033'}}
    return aes_cbc_encrypt(json.dumps(obj), CRYPT['KEY_14'], CRYPT['CRYPT_14_IV']), obj


def fake_har(phone='13800000009'):
    body, _ = envelope_body(phone)
    return json.dumps({'log': {'entries': [{
        'startedDateTime': '2026-12-17T22:38:35.000Z',
        'request': {'url': 'https://client.app.coc.10086.cn/biz-orange/LN/uamrandcodelogin/autoLogin',
                    'postData': {'text': body},
                    'headers': [{'name': 'Cookie', 'value': COOKIE}]},
        'response': {'status': 200, 'headers': []},
    }]}})


class ToolsLogicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        configure(self.tmp.name)
        self.pool = UnifiedLogins()

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_xk_pending_account(self):
        res = tools.import_account(self.pool, {'xk': XK, 'phone': '13800000001',
                                               'province': '371', 'city': '0375'})
        self.assertTrue(res['ok'])
        self.assertEqual(res['account']['status'], 'pending')
        self.assertTrue(res['account']['has_xk'])
        self.assertNotIn(XK, json.dumps(res))
        saved = self.pool.get('13800000001')
        self.assertEqual(saved.status, 'login_required')
        self.assertEqual(saved.app_context['cmcc12']['identity']['xk'], XK)

    def test_import_body_and_har(self):
        body, _ = envelope_body()
        res = tools.import_account(self.pool, {'body_b64': body})
        self.assertEqual(res['account']['phone_masked'], '138****0009')
        self.assertEqual(res['account']['province_code'], '371')
        res2 = tools.import_account(self.pool, {'har_text': fake_har('13800000010')})
        self.assertEqual(res2['account']['status'], 'ok')
        self.assertTrue(res2['account']['has_session'])
        payload = tools.accounts_payload(self.pool)
        self.assertEqual(payload['stats'], {'total': 2, 'ok': 1, 'pending': 1, 'invalid': 0})

    def test_decrypt_view_masked(self):
        body, _ = envelope_body()
        view = tools.decrypt_body_view(body)
        text = json.dumps(view)
        self.assertNotIn(XK, text)
        self.assertNotIn('13800000009', text)
        self.assertIn('138****0009', text)

    def test_refresh_all_partial_failure(self):
        tools.import_account(self.pool, {'har_text': fake_har('13800000011')})
        tools.import_account(self.pool, {'xk': 'b' * 72, 'phone': '13800000012'})

        def transport(action, phone, identity):
            if phone == '13800000011':
                return COOKIE
            raise AppLoginError('自动续期失败（mock）')

        res = tools.refresh_accounts(self.pool, transport=transport)
        self.assertEqual((res['total'], res['success']), (2, 1))
        saved = self.pool.get('13800000011')
        self.assertEqual(saved.app_context['tools']['refresh_count'], 1)

    def test_run_activity_ssrf_and_redact(self):
        tools.import_account(self.pool, {'har_text': fake_har()})
        saved = self.pool.get('13800000009')
        with self.assertRaises(AppLoginError):
            tools.run_activity(self.pool, saved, 'https://evil.example.com/x')
        with self.assertRaises(AppLoginError):
            tools.run_activity(self.pool, saved, 'http://wx.10086.cn/x')

        def http(method, url, headers, body=None):
            if '/qwhdsso/login' in url:
                return 200, {}, "loginPath = '/appTokenLogin?sid=SIDDEMO'"
            if 'appTokenLogin' in url:
                return 200, {}, json.dumps({'code': 'SUCCESS', 'data': {
                    'jwt': 'jwt-demo', 'url': 'https://wx.10086.cn/jump'}})
            if url.endswith('/jump'):
                return 200, {'set-cookie': 'QWHD_SESSION_TOKEN=sess-demo;Max-Age=1800'}, ''
            return 200, {}, json.dumps({'code': 'SUCCESS', 'phone': '13800000009',
                                        'session_token': 'sess-demo'})

        res = tools.run_activity(self.pool, saved,
                                 'https://wx.10086.cn/qwhdhub/qwhdmark/1021122301',
                                 http=http)
        self.assertTrue(res['ok'])
        text = json.dumps(res)
        self.assertNotIn('sess-demo', text)
        self.assertNotIn('13800000009', text)
        self.assertTrue(res['session']['has_session_token'])

    def test_session_actions_and_export_and_diag(self):
        tools.import_account(self.pool, {'har_text': fake_har()})
        saved = self.pool.get('13800000009')

        def http(method, url, headers, body=None):
            if '/qwhdsso/login' in url:
                return 200, {}, "loginPath = '/appTokenLogin?sid=SIDDEMO'"
            if 'appTokenLogin' in url:
                return 200, {}, json.dumps({'code': 'SUCCESS', 'data': {
                    'jwt': 'jwt-demo', 'url': 'https://wx.10086.cn/jump'}})
            if url.endswith('/jump'):
                return 200, {'set-cookie': 'QWHD_SESSION_TOKEN=sess-demo;Max-Age=1800'}, ''
            return 200, {}, json.dumps({'code': 'SUCCESS', 'data': {'phone': '13800000009'}})

        sid = tools.account_session(saved, 'sid', http=http)
        self.assertTrue(sid['ok'])
        h5 = tools.account_session(saved, 'h5', http=http)
        self.assertEqual(h5['result']['jwt_len'], len('jwt-demo'))
        info = tools.account_session(saved, 'userinfo', http=http)
        self.assertNotIn('13800000009', json.dumps(info))
        export = tools.app_token_export(self.pool)
        self.assertEqual(export['accounts'][0]['app_token'], COOKIE)
        diag = tools.diag(self.pool)
        self.assertTrue(any(c['name'] == '共享账号池' for c in diag['checks']))


class ToolsRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        configure(self.tmp.name)
        from pathlib import Path
        self.app = create_app(database_path=str(Path(self.tmp.name) / 'accounts.sqlite3'))
        self.app.testing = True
        self.http = self.app.test_client()
        self.http.get('/')

    def tearDown(self):
        self.tmp.cleanup()

    def test_tools_routes(self):
        resp = self.http.post('/api/tools/accounts/import',
                              json={'har_text': fake_har()})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        resp = self.http.get('/api/tools/accounts')
        data = resp.get_json()
        self.assertEqual(data['stats']['total'], 1)
        self.assertNotIn('13800000009', resp.get_data(as_text=True))
        account_id = data['accounts'][0]['id']
        body, _ = envelope_body()
        resp = self.http.post('/api/tools/decrypt', json={'body_b64': body})
        self.assertEqual(resp.status_code, 200)
        resp = self.http.get('/api/tools/diag')
        self.assertEqual(resp.status_code, 200)
        resp = self.http.get('/api/tools/openapi.json')
        self.assertIn('/api/tools/accounts', resp.get_json()['paths'])
        resp = self.http.get('/tools/docs')
        self.assertEqual(resp.status_code, 200)
        resp = self.http.post('/api/tools/app-token-file', json={'id': account_id})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('attachment', resp.headers.get('Content-Disposition', ''))
        resp = self.http.post('/api/tools/accounts/run',
                              json={'id': account_id, 'act_url': 'https://evil.example.com/'})
        self.assertEqual(resp.status_code, 400)

    def test_large_har_import_not_blocked_by_global_body_limit(self):
        # 真实 HAR 数 MB：全局 64KB 上限不得让导入 413。
        har = json.loads(fake_har())
        har['log']['entries'].append({'comment': 'x' * (512 * 1024)})
        resp = self.http.post('/api/tools/accounts/import',
                              json={'har_text': json.dumps(har)})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        resp = self.http.post('/api/device-pool/import',
                              json={'har_text': json.dumps(har)})
        self.assertNotEqual(resp.status_code, 413, resp.get_data(as_text=True))

    def test_no_standalone_tools_entry_all_in_accounts(self):
        # 入口收敛：无独立功能项/导航页，旧地址重定向到账号管理页签，
        # 工具接口归账号管理，不受功能开关门控。
        features = self.http.get('/api/features').get_json()['features']
        self.assertNotIn('account-tools', [f['id'] for f in features])
        resp = self.http.get('/account-tools')
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/accounts?tab=run', resp.headers.get('Location', ''))
        resp = self.http.post('/api/tools/decrypt', json={'body_b64': 'x'})
        self.assertNotEqual(resp.status_code, 423)
        resp = self.http.post('/api/tools/accounts/import', json={'har_text': fake_har()})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))

    def test_device_pool_routes_not_shadowed(self):
        # 路由函数与导入函数同名曾导致 synth/delete/rotate 必 500。
        resp = self.http.post('/api/device-pool/synth', json={})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        resp = self.http.post('/api/device-pool/rotate', json={'kind': 'rotate'})
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        resp = self.http.post('/api/device-pool/delete', json={'key': 'nope'})
        self.assertNotEqual(resp.status_code, 500, resp.get_data(as_text=True))

    def test_three_network_routes_mocked(self):
        class FakeFlow:
            def send_sms(self, phone):
                return {'sent': True, 'phone_masked': '138****0013',
                        'sms_request_id': 'req-1', 'retry_after': 60, 'expires_in': 600}

            def login(self, phone, code):
                return COOKIE

            @property
            def user_info(self):
                return {'provinceCode': '371', 'cityCode': '0375'}

            def export_context(self):
                return {'login_method': 'cmcc12', 'cmcc12': {'identity': {'xk': XK}}}

        with patch('workspace.accounts.cmcc12.Cmcc12LoginSession', FakeFlow):
            resp = self.http.post('/api/tools/three-network/send',
                                  json={'phone': '13800000013'})
            self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
            resp = self.http.post('/api/tools/three-network/login',
                                  json={'phone': '13800000013', 'code': '123456'})
            self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
            self.assertEqual(resp.get_json()['account']['status'], 'ok')


if __name__ == '__main__':
    unittest.main()
