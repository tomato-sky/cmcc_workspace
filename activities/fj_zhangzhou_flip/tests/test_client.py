import unittest
from activities.fj_zhangzhou_flip.client import FjZhangzhouFlipClient, SPEC
class Fake:
    def __init__(self): self.chance="CAN_PLAY"
    def call(self,path,**kw):
        if kw.get("write") and kw.get("before_submit"): kw["before_submit"]()
        if "getUserChance" in path: return {"code":self.chance}
        self.chance="CANNOT_PLAY"; return {"prizeName":"流量券"}
class Ctx: settings={}
class T(unittest.TestCase):
    def test_flip(self):
        c=FjZhangzhouFlipClient.__new__(FjZhangzhouFlipClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertEqual(r["prizes"][0]["name"],"流量券")
        self.assertEqual(SPEC["region"]["cities"],("596","0596"))
if __name__=="__main__": unittest.main()
