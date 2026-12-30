import unittest
from activities.fj_redpacket.client import FjRedpacketClient, SPEC
class Fake:
    def post(self,path,body=None,**kw):
        return {"list":[{"prizeDto":{"prizeName":"手气红包5元"}},{"prizeDto":{"prizeName":"流量"}}]}
class Ctx:
    settings={}
    def __init__(self): self.state={}
    def state_get(self,k,d=None): return self.state.get(k,d)
    def state_set(self,k,v): self.state[k]=v
class T(unittest.TestCase):
    def test_records_and_configure(self):
        c=FjRedpacketClient.__new__(FjRedpacketClient); c.context=Ctx(); c.session=Fake()
        self.assertEqual(c.observe()["remaining"],1)
        r=c.perform("configure",{"credential":"Bearer secret-token"},lambda:None)
        self.assertNotIn("secret-token",str(r))
        self.assertEqual(c.context.state["channel_credential"],"secret-token")
if __name__=="__main__": unittest.main()
