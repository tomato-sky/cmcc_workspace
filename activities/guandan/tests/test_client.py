import unittest
from contextlib import contextmanager

from activities.activity_common.base import ActivityError
from activities.guandan.client import GuandanClient


class Context:
    settings = {'max_draws': 5}


class FakeSession:
    def __init__(self):
        self.chances = 3
        self.draws = 0

    @contextmanager
    def connect(self):
        yield self

    def diy_tasks(self, component):
        return [{'taskId': 't1', 'taskStage': 'UNDO', 'name': '去掼蛋'},
                {'taskId': 't2', 'taskStage': 'DONE', 'name': '去追剧圈'}]

    def diy_remain(self, component):
        return {'winRemain': self.chances, 'remain': 0}

    def diy_draw(self, component, *, before_submit):
        before_submit()
        self.draws += 1
        self.chances -= 1
        if self.draws == 1:
            return [{'prizeName': '2元话费券'}]
        raise ActivityError('未中奖', 'NOT_WON', 409)


class GuandanClientTest(unittest.TestCase):
    def test_win_remain_and_stop_on_miss(self):
        session = FakeSession()
        client = GuandanClient(Context(), session=session)
        with client.connect():
            observed = client.observe()
            self.assertEqual(observed['remaining'], 3)
            result = client.perform('draw', {}, lambda: None)
        self.assertEqual(session.draws, 2)
        self.assertEqual(result['prizes'][0]['name'], '2元话费券')
        self.assertIn('未中奖', result['message'])


if __name__ == '__main__':
    unittest.main()
