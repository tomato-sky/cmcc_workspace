import unittest
from activities.bj_checkin.client import BjCheckinClient, SPEC
class Fake:
    def __init__(self): self.signed=False; self.flips=1
    def call(self,path,body=None,*,method="POST",params=None,write=False,before_submit=None,**kw):
        if write and before_submit: before_submit()
        if "getSignIn" in path: return {"isSignIn":self.signed,"signInList":[1,2]}
        if "queryStatus" in path: return {"count":self.flips}
        if "ActSignIn2023/doPrize" in path: self.signed=True; return {"prizelist":[{"prizeDesc":"1GB流量"}]}
        if "ActSignintoflip/doPrize" in path: self.flips=0; return {"prizelist":[{"prizeName":"话费券"}]}
        return {}
class Ctx: settings={"auto_flip":True}
class T(unittest.TestCase):
    def test_sign_and_flip(self):
        c=BjCheckinClient.__new__(BjCheckinClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertTrue(r["done"]); self.assertEqual(len(r["prizes"]),2)
        self.assertEqual(SPEC["region"]["label"],"北京移动")
if __name__=="__main__": unittest.main()
