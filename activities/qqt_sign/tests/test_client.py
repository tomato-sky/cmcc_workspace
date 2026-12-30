import unittest
from contextlib import contextmanager
from datetime import datetime

from activities.qqt_sign.client import QqtSignClient
from recharge.cmcc import SHANGHAI


class Context:
    login_id = 'login-1'
    app = None
    settings = {'max_resign': 3}

    def provider(self):
        return {'phone': '13800000001', 'cookie': 'JSESSIONID=x; UID=y'}


class Response:
    status_code = 200

    def __init__(self, data):
        self.data = data

    def json(self):
        return {'status': '1', 'data': self.data}


class FakeClient:
    def __init__(self):
        self.resigned = []
        self.rows = [
            {'signStatus': 0, 'reSign': True, 'dayNum': 3,
             'task': {'taskId': 101}},
            {'signStatus': 0, 'reSign': True, 'dayNum': 4,
             'task': {'taskId': 102}},
            {'signStatus': 0, 'reSign': False, 'dayNum': 5,
             'task': {'taskId': 103}},
            {'signStatus': 1, 'reSign': False, 'dayNum': 15},
        ]

    def post(self, url, data=None, json=None, headers=None, **kwargs):
        if url.endswith('/member/func/queryVipLevel.do'):
            return Response({'userLevel': '3', 'levelName': '白金卡',
                             'phone': '13800000001'})
        if url.endswith('/sign/finshResignTask'):
            self.resigned.append(json)
            for row in self.rows:
                if row.get('dayNum') == json['dayNum']:
                    row['signStatus'] = 1
                    row['reSign'] = False
            return Response({})
        raise AssertionError(url)

    def get(self, url, **kwargs):
        if url.endswith('/sign/info'):
            return Response({'signDates': self.rows, 'reSignNum': 2})
        raise AssertionError(url)


class QqtSignClientTest(unittest.TestCase):
    def test_only_explicit_resign_dates(self):
        fake = FakeClient()

        @contextmanager
        def opener():
            yield fake, {}

        client = QqtSignClient(
            Context(), session_opener=lambda: opener(),
            now=lambda: datetime(2026, 12, 15, 9, tzinfo=SHANGHAI))
        with client.connect():
            observed = client.observe()
            self.assertEqual(observed['remaining'], 2)
            result = client.perform('action', {}, lambda: None)
        self.assertEqual([row['dayNum'] for row in fake.resigned], [3, 4])
        self.assertTrue(result['done'])


if __name__ == '__main__':
    unittest.main()
