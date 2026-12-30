import unittest
from activities.lingxi_welfare.client import LingxiWelfareClient, _find_token
class FakeSession:
    def __init__(self): self.calls=[]; self.days=[False]*7
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append((path,body))
        if write and before_submit: before_submit()
        if path.endswith('diyQueryClockInRecordList'): return {'list':list(self.days)}
        if path.endswith('diyQueryAllPrize'): return []
        if path.endswith('diyQueryPrizeList'): return []
        if 'diyFinishClockIn' in path:
            from datetime import datetime
            from recharge.cmcc import SHANGHAI
            self.days[datetime.now(SHANGHAI).weekday()]=True; return {}
        return {}
class Ctx:
    settings={'auto_claim':True}
class T(unittest.TestCase):
    def test_token_extraction(self):
        token,url=_find_token([{'data':{'lingxi_sign_token':'abc.def','url':'https://wx.10086.cn/x'}}])
        self.assertEqual(token,'abc.def')
    def test_clock_in_flow(self):
        c=LingxiWelfareClient.__new__(LingxiWelfareClient)
        c.context=Ctx(); c.session=FakeSession(); c.sleep=lambda s:None; c._state=None
        c.chat=lambda ctx,payload,before_send=None: (before_send() if before_send else None,
            {'text':'','cards':[{'lingxi_sign_token':'tok123'}]})[1]
        result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done'])
        self.assertTrue(any('diyFinishClockIn' in p for p,_ in c.session.calls))
if __name__=='__main__': unittest.main()
