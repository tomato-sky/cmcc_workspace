import unittest
from contextlib import contextmanager

from activities.cloud_fun_ai.client import CloudFunAiClient
from features.checkin.client import CheckinError


class Context:
    login_id = 'login-1'
    cache = None
    app = None
    settings = {'auto_draw': True, 'auto_zhangting': True, 'max_draws': 5}

    def provider(self):
        return {'phone': '13800000001', 'cookie': 'JSESSIONID=x'}


class Cookies:
    def get(self, name):
        return 'jwt-value' if name == 'jwtToken' else None


class PageResponse:
    status_code = 200
    headers = {}


class FakeSession:
    def __init__(self):
        self.headers = {'jwtToken': 'jwt-value'}
        self.cookies = Cookies()
        self.page_urls = []

    def get(self, url, headers=None, **kwargs):
        self.page_urls.append(url)
        return PageResponse()


class FakeActivityClient:
    def __init__(self):
        self.session = FakeSession()
        self.chat_done = False
        self.module_draws = 0
        self.calls = []

    @contextmanager
    def connect(self):
        yield self

    def spec_token(self, source_id):
        self.calls.append(('spec', source_id))
        return 'one-time-ticket'

    def market_request(self, method, path, payload=None, *, headers=None):
        self.calls.append((method, path, payload))
        if path.endswith('/page/getmodule'):
            return {'moduleId': 'module-1', 'subtitle': '趣玩AI', 'flag': 1,
                    'taskIds': [
                        {'id': 'aizhushou', 'taskName': 'AI助手',
                         'isComplete': 1 if self.chat_done else 0},
                        {'id': '011', 'taskName': 'AI写真', 'isComplete': 0},
                    ]}
        if path.endswith('/timed/getmodule'):
            return []
        if path.endswith('/page/register'):
            return {}
        if path.endswith('/page/lottery'):
            self.module_draws += 1
            if self.module_draws == 1:
                return {'prizeId': 1, 'prizeName': '云盘空间', 'isWin': 1}
            raise CheckinError('抽奖次数不足', 'UPSTREAM_REJECTED', 409)
        if path.endswith('/page/zhangtingLottery'):
            return {'prizeId': 2, 'prizeName': 'AI豆', 'isWin': 1}
        raise AssertionError(path)


class FakeAiClient:
    def __init__(self, activity):
        self.activity = activity

    @contextmanager
    def connect(self):
        yield self

    def chat_once(self, prompt, *, before_send=None):
        if before_send:
            before_send()
        self.activity.chat_done = True
        return {'answer': '可以帮忙整理云盘文件。', 'completed': True,
                'dialogue_id': 'd1', 'session_id': 's1'}


class CloudFunAiClientTest(unittest.TestCase):
    def test_chat_then_draws(self):
        activity = FakeActivityClient()
        client = CloudFunAiClient(
            Context(), activity_client_factory=lambda: activity,
            ai_client_factory=lambda: FakeAiClient(activity))
        with client.connect():
            observed = client.observe()
            self.assertEqual(observed['remaining'], 1)
            result = client.perform('action', {}, lambda: None)
        self.assertTrue(activity.chat_done)
        self.assertEqual(len(result['prizes']), 2)
        self.assertTrue(result['done'])
        self.assertEqual(activity.session.page_urls[0].count('one-time-ticket'), 1)


if __name__ == '__main__':
    unittest.main()
