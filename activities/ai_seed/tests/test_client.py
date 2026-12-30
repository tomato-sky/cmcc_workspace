import unittest

from activities.ai_seed.client import AiSeedClient
class FakeSession:
    def __init__(self): self.calls=[]; self.bubbles=[{'recordId':9,'showName':'阳光值','showNum':10}]
    def post(self,path,body=None,*,write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path.endswith('getSlgCreditsHomePage'): return {'status':1,'unreceivedCreditsVOList':list(self.bubbles)}
        if path.endswith('queryGrowthValue'): return {'growthValue':30}
        if path.endswith('getTaskSignInfo'): return {'accumulateCount':3,'signToday':False}
        if path.endswith('getGrowthTaskList'): return [
            {'taskId':1,'taskType':1,'taskMainTitle':'浏览爱购','isFinish':0,'unfinishRedirectUrl':'https://x/online/abc'},
            {'taskId':2,'taskType':6,'taskMainTitle':'邀请好友','isFinish':0},
            {'taskId':3,'taskType':3,'taskMainTitle':'订购会员','isFinish':0}]
        if path.endswith('getGrowthBubble'): self.bubbles=[]; return {}
        return [{'awardName':'阳光值+10'}] if path.endswith('accumulateSign') else {}
class Ctx:
    settings={}
    def __init__(self): self.state={}
    def state_get(self,k,d=None): return self.state.get(k,d)
    def state_set(self,k,v): self.state[k]=v
class T(unittest.TestCase):
    def test_sign_free_tasks_and_bubbles_only(self):
        c=AiSeedClient.__new__(AiSeedClient); c.context=Ctx(); c.session=FakeSession(); c._state=None
        result=c.perform('action',{},lambda:None)
        joined=' '.join(c.session.calls)
        self.assertIn('accumulateSign',joined); self.assertIn('task/visit',joined)
        self.assertIn('getGrowthBubble',joined); self.assertEqual(len(result['prizes']),1)

if __name__=="__main__": unittest.main()
