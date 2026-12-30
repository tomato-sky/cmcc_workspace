import unittest
from unittest.mock import patch
from activities.fj_flow_bank.client import FjFlowBankClient
class Fake:
    def __init__(self): self.tasks=[{"id":1,"completeStatus":"0"}]; self.posts=0
    def get(self,path,**kw):
        if "taskInfo" in path: return list(self.tasks)
        return {"exchangeFlow":100,"exchangeFlowUnit":"MB"}
    def post(self,path,body=None,**kw):
        self.posts+=1
        if self.posts>=2: self.tasks[0]["completeStatus"]="1"
        return {}
class Ctx: settings={}
class T(unittest.TestCase):
    def test_two_reports(self):
        c=FjFlowBankClient.__new__(FjFlowBankClient); c.context=Ctx(); c.session=Fake()
        with patch("activities.fj_flow_bank.client.time.sleep",lambda s:None):
            r=c.perform("action",{},lambda:None)
        self.assertTrue(r["done"]); self.assertEqual(c.session.posts,2)
if __name__=="__main__": unittest.main()
