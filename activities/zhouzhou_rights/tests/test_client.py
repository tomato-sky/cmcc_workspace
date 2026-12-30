import unittest
from activities.activity_common.clients import CanvasActivityClient

class FakeSession:
    def __init__(self):
        self.remain=1; self.calls=[]; self.signed=False; self.visited=False
    def post(self,path,body=None,*,write=False,before_submit=None,accept_codes=()):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path.endswith('residueLotteryCount'): return self.remain
        if path.endswith('getTaskList'):
            return {'taskQueryTimeVOS':[{'taskId':1,'completedNum':1 if self.visited else 0,'totalNum':1}]}
        if path.endswith('getTaskSignInfo'):
            return {'accumulateCount':3,'signToday':self.signed}
        if path.endswith('/task/sign'): self.signed=True; return {}
        if path.endswith('/task/visit'): self.visited=True; return {}
        if path.endswith('/lottery/lottery'):
            self.remain=0
            return {'activitySales':{'salesUnitName':'5元话费券'},'lotteryRecord':'r1'}
        if path.endswith('receivePrize'): return {}
        return {}

class Ctx: settings={'auto_draw':True}

def client(**kw):
    c=CanvasActivityClient.__new__(CanvasActivityClient)
    c.context=Ctx(); c.activity_id=1; c.channel='P1'; c.referer='page'
    c.wtac='P1_'; c.task_pages={1:'wdqy'}; c.task_names={1:'浏览'}
    c.sign_task_id=kw.get('sign'); c.page_visit=None; c.scene=1; c.pause=0
    c.session=FakeSession(); c._state=None
    return c

class T(unittest.TestCase):
    def test_tasks_draw_and_receive(self):
        c=client()
        self.assertFalse(c.observe()['done'])
        result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'][0]['status'],'已领取')
        self.assertTrue(any(p.endswith('receivePrize') for p in c.session.calls))
    def test_sign_gate(self):
        c=client(sign=9); c.session.remain=0
        result=c.perform('action',{},lambda:None)
        self.assertTrue(c.session.signed)
        self.assertTrue(result['done'])
if __name__=='__main__': unittest.main()
