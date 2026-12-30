import unittest
from activities.fj_luck_wheel.client import FjLuckWheelClient
class Fake:
    def __init__(self): self.remain=0; self.tasks=[{"id":1,"taskType":2,"complete":False,"taskUrl":""},{"id":2,"taskType":3,"complete":False}]
    def get(self,path,**kw):
        if kw.get("write") and kw.get("before_submit"): kw["before_submit"]()
        if path.endswith("/index"): return {"surplusLuckCount":self.remain,"joinCount":0,"taskList":list(self.tasks)}
        if "/doTask/" in path: self.tasks[0]["complete"]=True; self.remain=1; return {}
        if path.endswith("/join"): self.remain=0; return {"prizeName":"2GB流量"}
        return {}
class Ctx: settings={"auto_draw":True}
class T(unittest.TestCase):
    def test_tasks_and_draw(self):
        c=FjLuckWheelClient.__new__(FjLuckWheelClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertEqual(r["prizes"][0]["name"],"2GB流量")
        self.assertFalse(c.session.tasks[1]["complete"])
if __name__=="__main__": unittest.main()
