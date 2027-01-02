import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from activities.activity_common.base import ActivityError
from activities.activity_common.region import account_region, region_applicable
from activities.hn_wheel.client import ENTRY, SCOPE, SPEC, HnWheelClient, make_client


class FakeSession:
    """Turntable page without /task/list or /redeem/getUserChance."""

    def __init__(self, remain=1, draw_result=None, tasks=None):
        self.remain = remain
        self.draw_result = draw_result
        self.tasks = tasks
        self.calls = []

    def call(self, path, body=None, *, method='GET', write=False,
             before_submit=None, **kw):
        self.calls.append((method, path))
        if write and before_submit:
            before_submit()
        if path == '/task/list':
            if self.tasks is None:
                raise ActivityError('官方响应格式异常', 'UPSTREAM_FORMAT', 409)
            return list(self.tasks)
        if path.startswith('/task/finish/'):
            for task in self.tasks or []:
                if str(task.get('taskId')) == path.rsplit('/', 1)[-1]:
                    task['taskStage'] = 'DONE'
            self.remain += 1
            return {}
        if path == '/redeem/getUserChance':
            raise ActivityError('官方响应格式异常', 'UPSTREAM_FORMAT', 409)
        if path == '/lottery/remain':
            return {'remain': self.remain}
        if path == '/lottery/lotterySafely':
            self.remain = max(0, self.remain - 1)
            if isinstance(self.draw_result, Exception):
                raise self.draw_result
            return self.draw_result
        return {}


def bare_client(session, settings=None):
    client = HnWheelClient.__new__(HnWheelClient)
    client.context = SimpleNamespace(
        settings={'auto_draw': True} if settings is None else settings)
    client.session = session
    client.tolerant_tasks = True
    client.remain_method = 'POST'
    client.draw_method = 'GET'
    client._state = None
    return client


class HnWheelTests(unittest.TestCase):
    def test_fixed_entry_without_token_and_opt_in(self):
        self.assertEqual(
            ENTRY,
            'https://wx.10086.cn/qwhdhub/turntable/1026122929'
            '?A_C_CODE=t8xDaptrft&channelId=P00000132578&yx=1418420208')
        params = parse_qs(urlsplit(ENTRY).query)
        self.assertEqual(set(params), {'A_C_CODE', 'channelId', 'yx'})
        self.assertNotIn('token', ENTRY.lower())
        self.assertEqual(SCOPE, 'qwhdhub:turntable:1026122929')
        self.assertEqual(SPEC['id'], 'hn-wheel')
        self.assertEqual(SPEC['own_scopes'], (SCOPE,))
        self.assertEqual(SPEC['region'],
                         {'label': '湖南移动', 'provinces': ('731',)})
        self.assertEqual(SPEC['period'], 'day')
        self.assertTrue(SPEC['repeatable'])
        # Entry confirmed but not yet verified with a real account.
        self.assertTrue(SPEC['default_enabled'])
        self.assertNotIn('entry_url', SPEC['extra_settings'])
        self.assertIn('auto_draw', SPEC['extra_settings'])
        self.assertIn('自动', SPEC['note'])

    def test_make_client_wires_fixed_entry_and_turntable_methods(self):
        context = SimpleNamespace(settings={'auto_draw': True})
        with patch('activities.activity_common.clients.QwhdSession') as factory:
            client = make_client(context)
        factory.assert_called_once_with(context, entry=ENTRY, scope=SCOPE)
        self.assertTrue(client.tolerant_tasks)
        self.assertEqual(client.remain_method, 'POST')
        self.assertEqual(client.draw_method, 'GET')

    def test_region_scoping(self):
        hunan = account_region({'province_code': '731', 'city_code': ''})
        self.assertEqual(hunan['name'], '湖南移动')
        self.assertIs(region_applicable(SPEC['region'], hunan), True)
        alias = account_region({'province_code': '0731', 'city_code': ''})
        self.assertIs(region_applicable(SPEC['region'], alias), True)
        fujian = account_region({'province_code': '591', 'city_code': ''})
        self.assertIs(region_applicable(SPEC['region'], fujian), False)
        unknown = account_region({'province_code': '', 'city_code': ''})
        self.assertIsNone(region_applicable(SPEC['region'], unknown))

    def test_draws_without_task_endpoints_and_tags_phone_coupon(self):
        from workspace.ledger import classify_award
        session = FakeSession(remain=1, draw_result={'prizeName': '2元券'})
        result = bare_client(session).perform('action', {}, lambda: None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'][0]['name'], '2元券')
        self.assertEqual(result['prizes'][0]['category'], 'phone_coupon')
        # Even a prize name without 话费 classifies as 话费券 in ledger.
        self.assertEqual(
            classify_award('2元券', result['prizes'][0]['category']),
            'phone_coupon')
        # Turntable methods, matching bj_weekend_wheel.
        self.assertIn(('POST', '/lottery/remain'), session.calls)
        self.assertIn(('GET', '/lottery/lotterySafely'), session.calls)
        self.assertNotIn(('GET', '/lottery/remain'), session.calls)

    def test_remain_zero_never_draws(self):
        session = FakeSession(remain=0, draw_result={'prizeName': '2元券'})
        client = bare_client(session)
        self.assertTrue(client.observe()['done'])
        result = client.perform('action', {}, lambda: None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'], [])
        self.assertNotIn(('GET', '/lottery/lotterySafely'), session.calls)

    def test_not_won_is_reported_not_raised(self):
        session = FakeSession(
            remain=1,
            draw_result=ActivityError('未中奖', 'NOT_WON', 409))
        result = bare_client(session).perform('draw', {}, lambda: None)
        self.assertEqual(result['prizes'], [])
        self.assertIn('未中奖', result['message'])

    def test_free_tasks_finished_invite_skipped_when_present(self):
        tasks = [{'taskId': 't1', 'taskStage': 'UNDO', 'name': '浏览活动页'},
                 {'taskId': 't2', 'taskStage': 'UNDO', 'name': '邀请好友'}]
        session = FakeSession(remain=0, draw_result={'prizeName': '5元券'},
                              tasks=tasks)
        result = bare_client(session).perform('action', {}, lambda: None)
        self.assertIn(('POST', '/task/finish/t1'), session.calls)
        self.assertNotIn(('POST', '/task/finish/t2'), session.calls)
        self.assertEqual(result['prizes'][0]['category'], 'phone_coupon')

    def test_auto_draw_off_only_does_tasks(self):
        tasks = [{'taskId': 't1', 'taskStage': 'UNDO', 'name': '浏览活动页'}]
        session = FakeSession(remain=1, draw_result={'prizeName': '5元券'},
                              tasks=tasks)
        client = bare_client(session, settings={'auto_draw': False})
        client.perform('action', {}, lambda: None)
        self.assertIn(('POST', '/task/finish/t1'), session.calls)
        self.assertNotIn(('GET', '/lottery/lotterySafely'), session.calls)


if __name__ == '__main__':
    unittest.main()
