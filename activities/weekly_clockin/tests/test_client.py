import unittest

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import DiyActivityClient


class FakeSession:
    def __init__(self): self.tasks=[{'taskId':'t1','taskStage':'UNDO','name':'打卡'}]; self.calls=[]
    def diy_config(self,aid): return {'elements':[{'componentName':'taskGroup','elementId':'c1'}],
                                      'play_methods':[],'rules':'规则'}
    def diy_tasks(self,c): return list(self.tasks)
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        self.tasks=[{'taskId':'t1','taskStage':'DONE','name':'打卡'}]; return {}


def play(name, component, lottery=False):
    row = {'actPlayMethod': {'name': name, 'componentId': component}}
    if lottery:
        row['actLotteryLogicInfo'] = {'prizes': [{'id': 'p1', 'name': '1元话费券'}]}
    return row


class FakeDrawSession:
    """DIY page with several play methods; draw behaviour per component.

    ``draws`` maps componentId -> callable(body) returning the drawn rows
    or raising ActivityError. Records remain/draw calls for assertions.
    """

    def __init__(self, plays, draws):
        self.plays, self.draws = plays, draws
        self.remain_calls, self.draw_calls = [], []

    def diy_config(self, aid):
        return {'elements': [{'componentName': 'taskGroup', 'elementId': 'c1'}],
                'play_methods': self.plays, 'rules': '规则'}

    def diy_tasks(self, component):
        return []

    def diy_remain(self, component):
        self.remain_calls.append(component)
        return {'remain': 1}

    def diy_draw(self, component, *, before_submit, body=None):
        self.draw_calls.append((component, body))
        before_submit()
        return self.draws[component](body)


def make_client(session):
    client = DiyActivityClient.__new__(DiyActivityClient)
    client.context = None
    client.activity_id = '1126095600'
    client.auto_draw = False
    client.session = session
    client._config = None
    client._components = None
    return client


def plugin_missing(body=None):
    raise ActivityError(
        '/api/diyNewcomerEVGift/_pri/diyLottery/lotterySafely/gift1插件不存在',
        'FAILED', 409)


class T(unittest.TestCase):
    def test_discover_and_finish(self):
        c = make_client(FakeSession())
        self.assertFalse(c.observe()['done'])
        self.assertTrue(c.perform('action', {}, lambda: None)['done'])

    def test_discover_only_true_lottery_components(self):
        # 周周打卡页面同时有新人礼等非抽奖玩法：抽奖组件只留带
        # actLotteryLogicInfo 或抽奖语义名称的，任务组件仍含全部。
        session = FakeDrawSession(
            [play('新人礼', 'gift1'),
             play('幸运抽奖机', 'draw1', lottery=True),
             play('翻牌赢好礼', 'flip1'),
             play('每日打卡', 'sign1')],
            {})
        client = make_client(session)
        tasks, lottery = client._discover()
        self.assertEqual(lottery, ['draw1', 'flip1'])
        self.assertEqual(tasks, ['c1', 'gift1', 'draw1', 'flip1', 'sign1'])
        client.observe()
        # observe 只读筛选后的抽奖组件（读到第一个 remain 即停），
        # 不碰新人礼/打卡组件。
        self.assertEqual(session.remain_calls, ['draw1'])

    def test_discover_falls_back_to_all_without_lottery_signal(self):
        # coupon_39 等未知结构：没有任何抽奖信号时回退到全部组件。
        session = FakeDrawSession(
            [play('每日领券', 'coupon1'), play('活动说明', 'info1')], {})
        _tasks, lottery = make_client(session)._discover()
        self.assertEqual(lottery, ['coupon1', 'info1'])

    def test_plugin_missing_retries_post_body_form(self):
        def draw(body):
            if body is None:
                plugin_missing()
            return [{'prizeName': '1元话费券'}]

        session = FakeDrawSession([play('每日领券', 'coupon1')],
                                  {'coupon1': draw})
        result = make_client(session).perform('draw', {}, lambda: None)
        self.assertEqual(result['prizes'],
                         [{'name': '1元话费券', 'status': '已中奖'}])
        self.assertEqual(session.draw_calls, [
            ('coupon1', None),
            ('coupon1', {'componentId': 'coupon1',
                         'activityId': '1126095600'}),
        ])

    def test_plugin_missing_both_forms_skips_and_continues(self):
        session = FakeDrawSession(
            [play('新人礼', 'gift1'), play('每日领券', 'coupon1')],
            {'gift1': plugin_missing,
             'coupon1': lambda body: [{'prizeName': '0.39元话费券'}]})
        result = make_client(session).perform('draw', {}, lambda: None)
        self.assertEqual(result['prizes'],
                         [{'name': '0.39元话费券', 'status': '已中奖'}])
        self.assertIn('跳过', result['message'])
        self.assertIn('非抽奖组件', result['message'])
        self.assertEqual([c for c, _b in session.draw_calls],
                         ['gift1', 'gift1', 'coupon1'])

    def test_uncertain_plugin_error_is_not_retried(self):
        def draw(body):
            raise ActivityError('插件不存在', 'RESULT_UNCERTAIN', 409,
                                uncertain=True)

        session = FakeDrawSession([play('每日领券', 'coupon1')],
                                  {'coupon1': draw})
        with self.assertRaises(ActivityError):
            make_client(session).perform('draw', {}, lambda: None)
        self.assertEqual(len(session.draw_calls), 1)


if __name__ == '__main__':
    unittest.main()
