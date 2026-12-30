import unittest
from contextlib import contextmanager
from activities.cloud_boost.client import CloudBoostClient
class FakeCloud:
    device_id='B'+'x'*40
    def __init__(self): self.pending=[{'recordId':1,'cloudType':0,'cloudNum':5},
                                      {'recordId':2,'cloudType':1,'cloudNum':3,'acceptDate':'2026-12-29'}]
    @contextmanager
    def connect(self): yield self
    def state(self): return {'total':100,'signCount':9,'monthDays':4,'receiveList':list(self.pending)}, True
    def receive(self,record): self.pending.remove(record); return {}
    def set_device(self,device): self.device_id=device['deviceId']
class Ctx:
    settings={}; login_id='a1'; app=None
    def state_get(self,k,d=None): return d
    def state_set(self,k,v): pass
class T(unittest.TestCase):
    def test_receive_pending(self):
        fake=FakeCloud()
        c=CloudBoostClient(Ctx(), client_factory=lambda: fake)
        with c.connect():
            self.assertFalse(c.observe()['done'])
            result=c.perform('action',{},lambda:None)
        self.assertTrue(result['done']); self.assertEqual(len(result['prizes']),2)
if __name__=='__main__': unittest.main()
