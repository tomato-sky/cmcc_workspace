import unittest
from activities.fj_cultivate.client import FjCultivateClient, SPEC
class Fake:
    def __init__(self): self.signed=False; self.fodder=500; self.stage="0"
    def get(self,path,**kw): return self.call(path,**kw)
    def call(self,path,body=None,*,method="GET",write=False,before_submit=None,**kw):
        if write and before_submit: before_submit()
        if "getSignInfo" in path: return {"todaySign":self.signed}
        if "doSign" in path: self.signed=True; return {"fodder":600}
        if "getDailyReceiveTask" in path: return {"taskStatus":"RECEIVED"}
        if "getNextReceiveTask" in path: return {"taskStatus":"UN_DO"}
        if "getMeetTask" in path: return {"taskDtoList":[]}
        if "getUserTasks" in path: return [{"id":1,"taskStatus":"UN_DO","completeType":"VISIT","taskUrls":""}]
        if "doTask" in path: return {}
        if "getUserStageInfo" in path: return {"status":self.stage}
        if "getIndexInfo" in path: return {"fodderSurplus":self.fodder,"feedCountToday":0}
        if "batchFeed" in path:
            self.fodder-=250
            if self.fodder<250: self.stage="1"
            return {}
        if "receiveStagePrize" in path: return {"prizeDto":{"prizeName":"1元话费"}}
        return {}
class Ctx:
    settings={"auto_feed":True}
class T(unittest.TestCase):
    def test_loop(self):
        c=FjCultivateClient.__new__(FjCultivateClient); c.context=Ctx(); c.session=Fake()
        r=c.perform("action",{},lambda:None)
        self.assertEqual(r["prizes"][0]["name"],"1元话费")
if __name__=="__main__": unittest.main()
