import unittest
from activities.fj_xunbao.client import FjXunbaoClient
class Fake:
    def __init__(self): self.dice=2
    def post(self,path,body=None,**kw):
        if kw.get("write") and kw.get("before_submit"): kw["before_submit"]()
        if "activity/status" in path: return {"activityPeriod":"2026"}
        if "activity/init" in path: return {"canRoll":self.dice>0,"diceBalance":self.dice,"currentSeq":1,"treasureClaimRequired":False}
        if "task/list" in path: return {"tasks":[{"taskCode":"TASK_1501","status":"0"}]}
        if "prize/list" in path: return {"records":[]}
        if "dice/roll" in path: self.dice-=1; return {"moves":[]}
        return {}
    def get(self,path,**kw): return {}
class Ctx: settings={}
class T(unittest.TestCase):
    def test_roll(self):
        c=FjXunbaoClient.__new__(FjXunbaoClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertIn("投骰2次",r["message"])
if __name__=="__main__": unittest.main()
