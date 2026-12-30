import unittest

from activities.aigou_seckill.client import AigouSeckillClient
class FakeSession:
    def __init__(self,live=True): self.live=live; self.calls=[]
    def get(self,path,**kw): return {'subActivityList':[{'id':7,'activityStatus':'1' if self.live else '0','startTime':'10:00','endTime':'11:00'}]}
    def post(self,path,body=None,*,write=False,before_submit=None,**kw):
        self.calls.append((path,body))
        if before_submit: before_submit()
        return {'prizeName':'1元话费券'}
class T(unittest.TestCase):
    def test_only_live_session_submits(self):
        c=AigouSeckillClient.__new__(AigouSeckillClient); c.context=None; c.session=FakeSession(False); c._sessions=None
        self.assertFalse(c.perform('action',{},lambda:None)['done']); self.assertEqual(c.session.calls,[])
        c.session=FakeSession(True); c._sessions=None
        result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done']); self.assertEqual(result['prizes'][0]['name'],'1元话费券')

if __name__=="__main__": unittest.main()
