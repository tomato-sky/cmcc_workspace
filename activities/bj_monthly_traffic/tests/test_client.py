import unittest
from activities.bj_monthly_traffic.client import BjMonthlyTrafficClient, SPEC
class Fake:
    def __init__(self):
        self.tasks=[{"id":1,"title":"浏览","status":"1","taskType":4},
                    {"id":2,"title":"邀请好友","status":"1","taskType":2},
                    {"id":3,"title":"领奖","status":"2","taskType":4}]
        self.tree={"fruit_info":[{"id":9,"status":"1","type":1}],"wateringCount":1,"signFruit":1,"level":3}
    def call(self,path,body=None,*,method="GET",params=None,write=False,before_submit=None,**kw):
        if write and before_submit: before_submit()
        if "queryMyTaskList" in path: return {"task_info":list(self.tasks),"curTaskNum":5,"awardInfo":[{"awardName":"stage","stageNum":5,"awardState":"1"}]}
        if "lookFlowTree" in path: return dict(self.tree)
        if "watering" in path: self.tree["wateringCount"]=0; return {}
        if "pickSign" in path: self.tree["signFruit"]=0; return {"traffic_num":10}
        if "pickFruit" in path: self.tree["fruit_info"]=[]; return {"traffic_num":5}
        if "skipTask" in path: self.tasks[0]["status"]="2"; return {}
        if "getExperience" in path:
            for t in self.tasks:
                if str(t["status"])=="2": t["status"]="3"
            return {}
        if "customStage" in path: return {"prizelist":[{"prizeName":"2GB流量"}]}
        return {}
class Ctx: settings={}
class T(unittest.TestCase):
    def test_core_loop(self):
        c=BjMonthlyTrafficClient.__new__(BjMonthlyTrafficClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertEqual(r["prizes"][0]["name"],"2GB流量")
        self.assertEqual(c.session.tasks[1]["status"],"1")  # invite untouched
if __name__=="__main__": unittest.main()
