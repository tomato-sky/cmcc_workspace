import unittest
from activities.activity_common.clients import QwhdLotteryClient
class FakeSession:
    def __init__(self):
        self.chance=1; self.calls=[]
        self.tasks=[{'taskId':'t1','taskStage':'UNDO','name':'浏览'},
                    {'taskId':'t2','taskStage':'UNDO','name':'邀请好友'}]
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path=='/task/list': return list(self.tasks)
        if path.startswith('/task/finish/'):
            self.tasks[0]['taskStage']='DONE'; return {}
        if path in ('/redeem/getUserChance','/lottery/remain'):
            return {'remain':self.chance}
        if path=='/lottery/lotterySafely':
            self.chance=0; return {'prizeName':'流量券'}
        return {}
class Ctx: settings={'auto_draw':True}
class T(unittest.TestCase):
    def test_finish_free_and_draw(self):
        c=QwhdLotteryClient.__new__(QwhdLotteryClient)
        c.context=Ctx(); c.session=FakeSession(); c._state=None
        c.tolerant_tasks=False; c.remain_method='GET'; c.draw_method='POST'
        result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'][0]['name'],'流量券')
        self.assertNotIn('/task/finish/t2',c.session.calls)
if __name__=='__main__': unittest.main()
