import unittest

from activities.rate_gift.client import RateGiftClient
class FakeSession:
    def __init__(self): self.calls=[]; self.chance=True; self.balance=10
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path=='/assess/markStatus': return {'chance':self.chance,'score':10}
        if path=='/account/query': return {'balance':self.balance}
        if path=='/activity/info': return {'prizes':[{'id':1,'name':'2元话费券','exchangePrice':20}]}
        if path=='/assess/prizeStatus': return {'remain':4,'prizeStatusHashMap':{'1':{'stockStatus':True,'chanceStatus':True}}}
        if path=='/assess/assess': self.chance=False; self.balance+=10; return {}
        if path=='/assess/redeem': self.balance-=20; return {}
        raise AssertionError(path)
class Ctx:
    settings={'auto_redeem':True}
    def state_get(self,k,d=None): return d
    def state_set(self,k,v): pass
class T(unittest.TestCase):
    def test_evaluate_then_redeem(self):
        c=RateGiftClient.__new__(RateGiftClient); c.context=Ctx(); c.session=FakeSession(); c._state=None
        obs=c.observe(); self.assertFalse(obs['done'])
        result=c.perform('action',{},lambda:None)
        self.assertIn('/assess/assess',c.session.calls); self.assertIn('/assess/redeem',c.session.calls)
        self.assertEqual(result['prizes'][0]['name'],'2元话费券')

if __name__=="__main__": unittest.main()
