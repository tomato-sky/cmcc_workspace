import unittest
from activities.aim_family.client import AimFamilyClient

class FakeSession:
    def __init__(self):
        self.remain=1; self.calls=[]
        self.tasks=[{'taskId':'t1','taskStage':'UNDO','type':'browse','param':'p'},
                    {'taskId':'t2','taskStage':'UNDO','type':'business','param':'q'}]
    def diy_tasks(self,c): return list(self.tasks)
    def diy_remain(self,c): return {'remain':self.remain,'winRemain':0}
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path.endswith('getOneTaskInfo'): return {'cToken':'ct','scanTime':0}
        if path.endswith('openFinish'):
            self.tasks[0]['taskStage']='DONE'; return {}
        if path.endswith('queryCoupons'): return [{'id':7,'name':'话费券'}]
        if path.endswith('lotterySafely'):
            self.remain=0; return {'prizeName':'2元话费券'}
        return {}

class Ctx: settings={'auto_draw':True}

class T(unittest.TestCase):
    def test_browse_only_and_flip(self):
        c=AimFamilyClient.__new__(AimFamilyClient)
        c.context=Ctx(); c.session=FakeSession(); c._state=None
        result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done'])
        self.assertEqual(result['prizes'][0]['name'],'2元话费券')
        # business task never sent to the open gateway
        self.assertEqual(c.session.calls.count('/api/open/_pub/task/getOneTaskInfo'),1)
if __name__=='__main__': unittest.main()
