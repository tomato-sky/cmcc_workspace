import unittest

from activities.lucky_three.client import LuckyThreeClient, SPEC
class FakeSession:
    def __init__(self): self.calls=[]
    def post(self,path,body=None,*,write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path.endswith('getTaskSignInfo'): return {'accumulateCount':2,'signToday':False}
        return [{'awardName':'2GB流量日包券'}]
class Ctx:
    def __init__(self): self.state={}
    def state_get(self,k,d=None): return self.state.get(k,d)
    def state_set(self,k,v): self.state[k]=v
class T(unittest.TestCase):
    def test_sign_and_ended_spec(self):
        self.assertFalse(SPEC['default_enabled']); self.assertTrue(SPEC['end_at'].startswith('2026-10-10'))
        c=LuckyThreeClient.__new__(LuckyThreeClient); c.context=Ctx(); c.session=FakeSession(); c._sign=None
        result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done']); self.assertEqual(result['prizes'][0]['name'],'2GB流量日包券')

if __name__=="__main__": unittest.main()
