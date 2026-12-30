import unittest
from activities.liaoning_draw.client import LiaoningDrawClient, SPEC


class FakeSession:
    def __init__(self):
        self.tasks = [
            {'taskId': 't1', 'name': '浏览活动', 'type': 'browse',
             'url': '/qwhdhub/task/startBrowse?dwzCode=x', 'taskStage': 'UNDO'},
            {'taskId': 't2', 'name': '邀请好友', 'type': 'share_view',
             'url': '/share', 'taskStage': 'UNDO'}]
        self.draws = 0
        self.session = self

    def call(self, path, body=None, *, method='GET', write=False,
             before_submit=None, **kw):
        if write and before_submit:
            before_submit()
        if path == '/task/list':
            return list(self.tasks)
        if path == '/lottery/lotterySafely':
            self.draws += 1
            return {'prizeName': '充值9折券'}
        return {}

    def get(self, url, **kw):
        self.tasks[0]['taskStage'] = 'DONE'
        return object()


class Ctx:
    settings = {'auto_draw': True}

    def __init__(self):
        self.state = {}

    def state_get(self, key, default=None):
        return self.state.get(key, default)

    def state_set(self, key, value):
        self.state[key] = value


class T(unittest.TestCase):
    def test_region_and_draw(self):
        self.assertEqual(SPEC['region']['provinces'], ('211',))
        client = LiaoningDrawClient.__new__(LiaoningDrawClient)
        client.context = Ctx()
        client.session = FakeSession()
        result = client.perform('action', {}, lambda: None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'][0]['name'], '充值9折券')
        self.assertEqual(client.session.draws, 1)
        self.assertTrue(client.observe()['done'])


if __name__ == '__main__':
    unittest.main()
