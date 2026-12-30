import unittest

from activities.bill26.client import Bill26Client


class Context:
    login_id = 'login-1'
    cache = None
    app = None
    settings = {'auto_draw': True, 'max_draws': 3, 'stop_on_miss': True,
                'match_code': 'ABCD1234'}

    def provider(self):
        return {'phone': '13800000001', 'cookie': 'JSESSIONID=x', 'profile': {}}


class Response:
    status_code = 200
    headers = {}

    def __init__(self, data):
        self.data = data

    def json(self):
        return {'code': '0', 'data': self.data}


class FakeSession:
    def __init__(self):
        self.headers = {}
        self.ready = False
        self.tickets = 2
        self.calls = []

    def post(self, url, json=None, headers=None, **kwargs):
        path = url.rsplit('/bill26', 1)[-1]
        self.calls.append((path, json, headers or {}))
        if path == '/entry':
            return Response({'ticketCount': self.tickets,
                             'reportReady': self.ready,
                             'activityState': 'NORMAL', 'dailyTicket': True})
        if path == '/matchList':
            return Response({'ticketCount': self.tickets,
                             'me': {'reportId': 'SELF1234'},
                             'quota': {'matchedToday': 0, 'inputUsed': 0,
                                       'inputLimit': 10},
                             'round': {'myTag': '夜猫子', 'seekingTagName': '早起鸟'}})
        if path == '/prepare':
            self.ready = True
            return Response({'ticketCount': self.tickets,
                             'report': {'identityTag': '夜猫子',
                                        'reportId': 'SELF1234'}})
        if path == '/draw':
            self.tickets -= 1
            return Response({'ticketCount': self.tickets,
                             'resultStatus': 'WIN',
                             'prize': {'name': '1GB日包'}})
        if path == '/match':
            return Response({'result': 'MATCHED', 'eventId': 'evt-1'})
        if path == '/ackEvent':
            return Response({})
        raise AssertionError(path)

    def close(self):
        pass


class Bill26ClientTest(unittest.TestCase):
    def make(self):
        client = Bill26Client(Context())
        client.session = FakeSession()
        return client

    def test_prepare_and_draw(self):
        client = self.make()
        observed = client.observe()
        self.assertFalse(observed['done'])
        self.assertEqual(observed['fields']['本号暗号'], 'SELF1234')
        result = client.perform('action', {}, lambda: None)
        self.assertEqual(len(result['prizes']), 2)
        self.assertTrue(result['observation']['done'])
        draw_headers = [h for p, _b, h in client.session.calls if p == '/draw']
        self.assertTrue(all(h.get('Idempotency-Key') for h in draw_headers))

    def test_match_ack(self):
        client = self.make()
        client.session.ready = True
        result = client.perform('match', {}, lambda: None)
        self.assertIn('匹配成功', result['message'])
        self.assertIn('/ackEvent', [p for p, _b, _h in client.session.calls])


if __name__ == '__main__':
    unittest.main()
