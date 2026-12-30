import unittest
from activities.bj_weekend_wheel.client import BjWeekendWheelClient, SPEC
class Fake:
    def __init__(self): self.remain=1
    def call(self,path,body=None,*,method="GET",write=False,before_submit=None,**kw):
        if write and before_submit: before_submit()
        if path=="/lottery/remain": return self.remain
        if path=="/lottery/lotterySafely": self.remain=0; return {"prizeName":"流量券"}
        return {}
class Ctx: settings={}
class T(unittest.TestCase):
    def test_draw(self):
        c=BjWeekendWheelClient.__new__(BjWeekendWheelClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertEqual(r["prizes"][0]["name"],"流量券")
        self.assertEqual(SPEC["weekdays"],(5,6))
if __name__=="__main__": unittest.main()
