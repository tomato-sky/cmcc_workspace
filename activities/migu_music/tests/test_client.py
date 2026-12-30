import unittest
from datetime import datetime
from urllib.parse import urlsplit

from activities.migu_music.client import MiguMusicClient, migu_encode, migu_sign
from recharge.cmcc import SHANGHAI


class Context:
    login_id = 'login-1'
    cache = None
    app = None
    settings = {'song_minutes': 0}

    def provider(self):
        return {'phone': '13800000001', 'cookie': 'JSESSIONID=x'}


class Response:
    status_code = 200
    headers = {}

    def __init__(self, data):
        self.data = data

    def json(self):
        return {'code': '000000', 'info': 'success', 'data': self.data}


class FakeSession:
    def __init__(self):
        self.headers = {'pacmtoken': 'token', 'uid': '42',
                        'msisdn': '13800000001'}
        self.signed = False
        self.login_done = False
        self.reported = set()
        self.song_claimed = False
        self.calls = []

    def request(self, method, url, headers=None, data=None, **kwargs):
        path = urlsplit(url).path
        self.calls.append(path)
        if path == '/act-task/query-tasks':
            return Response([
                {'id': 'xrrw', 'taskName': '登录即送',
                 'completeTime': 1 if self.login_done else 0,
                 'needCompleteTime': 1},
                {'id': 'qsq', 'taskName': '社区任务',
                 'completeTime': 1 if 'qsq' in self.reported else 0,
                 'needCompleteTime': 1},
            ])
        if path == '/act-jbzx/new-user-receive/status':
            return Response({'signTask': True})
        if path == '/act-jbzx/sign/status':
            return Response({'isSign': self.signed, 'signNum': 3,
                             'currentDay': 15, 'days': []})
        if path == '/act-jbzx/song-task/v2.0':
            return Response({'songTime': 30000, 'tasks': [
                {'id': 'SONG_1', 'status': 2 if self.song_claimed else 1}]})
        if path == '/act-jbzx/ai-bean/query-available':
            return Response({'availableNum': 18 if self.song_claimed else 10})
        if path == '/act-task/login-access':
            self.login_done = True
            return Response({})
        if path == '/act-jbzx/sign':
            self.signed = True
            return Response({})
        if path == '/act-task/task-report':
            self.reported.add('qsq')
            return Response({})
        if path == '/act-jbzx/receive-task-rewards/v2.0':
            self.song_claimed = True
            return Response({'aiBeanNum': 8})
        raise AssertionError(path)

    def close(self):
        pass


class MiguMusicClientTest(unittest.TestCase):
    def test_sign_vectors(self):
        self.assertEqual(migu_sign(b''),
                         '330D403813C5F7041929D523A6CB22D9')
        self.assertEqual(
            migu_sign(b'/act-task/query-tasksABC1794758400000'),
            '6427F8A3E9A857D4EF7BB468599AB8DF')
        self.assertTrue(migu_encode('uid=42').isupper())

    def test_daily_tasks(self):
        client = MiguMusicClient(
            Context(),
            now=lambda: datetime(2026, 12, 15, 9, tzinfo=SHANGHAI))
        client.snapshot = {'phone': '13800000001', 'id': 'login-1'}
        client.session = FakeSession()
        observed = client.observe()
        self.assertFalse(observed['done'])
        result = client.perform('action', {}, lambda: None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'][0]['amount'], 8)


if __name__ == '__main__':
    unittest.main()
