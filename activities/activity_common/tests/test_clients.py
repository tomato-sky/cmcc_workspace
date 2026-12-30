"""Shared APP credential preparation for expansion activities.

Regression: _snapshot used double-escaped regexes (r'\\d', r'\\s'), so a
real phone/cookie never matched and every generic-client activity
（幸运转转赚/掼蛋/AI尝鲜/周周有权益/灵犀福利官/天天砸金蛋/好运摇一摇…)
reported APP_LOGIN_REQUIRED on every run while older own-client modules
worked. These fake-session tests pin the valid path, the explicit failure
reasons, and the one-shot APP credential refresh on SSO rejection.
"""
from types import SimpleNamespace
import unittest

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import Coc3Session, QwhdSession, _snapshot

PHONE = '18500002237'
GOOD = {'phone': PHONE, 'cookie': 'JSESSIONID=abc; UID=uid1',
        'profile': {'provinceCode': '31', 'cityCode': '310'}}


class FakeCookies:
    def __init__(self):
        self.jar = []

    def clear(self):
        self.jar.clear()


class FakeResponse:
    def __init__(self, payload, status_code=200, text=''):
        self._payload, self.status_code, self.text = payload, status_code, text
        self.url = 'https://wx.10086.cn/qwhdhub/entry'

    def json(self):
        return self._payload


class FakeHttpSession:
    """COC3 auth endpoint: token only for the fresh cookie ticket."""

    def __init__(self, fresh_cookie='JSESSIONID=abc'):
        self.headers, self.cookies, self.requests = {}, FakeCookies(), []
        self.fresh_cookie = fresh_cookie

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        ticket = (kwargs.get('json') or {}).get('ticket', '')
        if self.fresh_cookie in ticket:
            data = {'token': 'tok', 'mobileMask': '185****2237'}
        else:
            data = {}
        return FakeResponse({'code': '0', 'data': data})

    def post(self, url, **kwargs):
        self.cookies.jar.append(
            SimpleNamespace(name='QWHD_SESSION_TOKEN', value='qwhd-token'))
        return FakeResponse({'code': 'SUCCESS',
                             'data': {'url': 'https://wx.10086.cn/cb'}})

    def close(self):
        pass


class FakeContext:
    def __init__(self, snapshot, recover=None):
        self.snapshot = snapshot
        self.provider = lambda: self.snapshot
        self.cache, self.app, self.login_id = None, None, 'a1'
        self.recover = recover
        self.settings, self.state = {}, {}

    def state_get(self, key, default=None):
        return self.state.get(key, default)

    def state_set(self, key, value):
        self.state[key] = value


class SnapshotTests(unittest.TestCase):
    def test_valid_shared_snapshot_is_accepted(self):
        for cookie in ('JSESSIONID=abc', 'UID=u; JSESSIONID=abc; ticketID=t',
                       'UID=u;JSESSIONID=abc'):
            snap = _snapshot(lambda c=cookie: {**GOOD, 'cookie': c})
            self.assertEqual(snap['phone'], PHONE)

    def test_failure_reasons_are_explicit(self):
        cases = [
            (lambda: None, '不存在'),
            (lambda: {**GOOD, 'primary_status': 'login_required'}, '判定失效'),
            (lambda: {**GOOD, 'phone': ''}, '手机号'),
            (lambda: {**GOOD, 'cookie': 'UID=only'}, 'JSESSIONID'),
        ]
        for provider, fragment in cases:
            with self.assertRaises(ActivityError) as caught:
                _snapshot(provider)
            self.assertEqual(caught.exception.code, 'APP_LOGIN_REQUIRED')
            self.assertIn(fragment, str(caught.exception))


class Coc3ConnectTests(unittest.TestCase):
    def test_connect_prepares_session_from_shared_snapshot(self):
        http = FakeHttpSession()
        session = Coc3Session(FakeContext(dict(GOOD)), entry='https://dev.coc.10086.cn/x',
                              session_factory=lambda: http)
        with session.connect():
            self.assertEqual(http.headers['phone'], 'tok')
        self.assertEqual(len(http.requests), 1)

    def test_sso_rejection_refreshes_app_credential_once_and_retries(self):
        context = FakeContext({**GOOD, 'cookie': 'JSESSIONID=stale; UID=uid1'})
        recovered = []

        def recover(snapshot):
            recovered.append(snapshot['cookie'])
            context.snapshot = {**GOOD, 'cookie': 'JSESSIONID=fresh; UID=uid1'}

        context.recover = recover
        http = FakeHttpSession(fresh_cookie='JSESSIONID=fresh')
        session = Coc3Session(context, entry='https://dev.coc.10086.cn/x',
                              session_factory=lambda: http)
        with session.connect():
            self.assertEqual(http.headers['phone'], 'tok')
        self.assertEqual(len(recovered), 1)
        self.assertEqual(len(http.requests), 2)

    def test_broken_cookie_is_refreshed_before_connect(self):
        context = FakeContext({**GOOD, 'cookie': 'UID=only'})

        def recover(_snapshot_arg):
            context.snapshot = dict(GOOD)

        context.recover = recover
        http = FakeHttpSession()
        session = Coc3Session(context, entry='https://dev.coc.10086.cn/x',
                              session_factory=lambda: http)
        with session.connect():
            self.assertEqual(http.headers['phone'], 'tok')

    def test_refresh_failure_reports_reason_not_generic_login(self):
        context = FakeContext({**GOOD, 'cookie': 'JSESSIONID=stale; UID=uid1'})

        def recover(_snapshot_arg):
            error = Exception('APP 会话需要短信验证')
            error.login_required = True
            raise error

        context.recover = recover
        http = FakeHttpSession(fresh_cookie='JSESSIONID=fresh')
        session = Coc3Session(context, entry='https://dev.coc.10086.cn/x',
                              session_factory=lambda: http)
        with self.assertRaises(ActivityError) as caught:
            with session.connect():
                pass
        self.assertIn('自动刷新共享 APP 凭据失败', str(caught.exception))
        self.assertIn('短信验证', str(caught.exception))


class QwhdConnectTests(unittest.TestCase):
    def test_own_scope_login_path_is_parsed_and_session_prepared(self):
        http = FakeHttpSession()
        context = FakeContext(dict(GOOD))
        session = QwhdSession(context, entry='https://wx.10086.cn/qwhdhub/goldeneggs/1',
                              scope='qwhdhub:goldeneggs:1',
                              session_factory=lambda: http)
        session.auth._follow = lambda client, url, source: FakeResponse(
            {}, text="var loginPath = '/appTokenLogin?sid=abc123';")
        session.auth._current = lambda snapshot: None
        with session.connect():
            self.assertIs(session.session, http)


if __name__ == '__main__':
    unittest.main()
