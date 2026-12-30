import unittest

from activities.game_fee.client import GameFeeClient
class FakeSession:
    def __init__(self): self.tasks=[{'taskId':'t1','taskStage':'UNDO','name':'玩游戏'}]; self.calls=[]
    def diy_tasks(self,c): return list(self.tasks)
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        self.tasks=[{'taskId':'t1','taskStage':'DONE','name':'玩游戏'}]; return {}
class T(unittest.TestCase):
    def test_weekly_tasks(self):
        c=GameFeeClient.__new__(GameFeeClient); c.context=None; c.session=FakeSession()
        self.assertFalse(c.observe()['done'])
        self.assertTrue(c.perform('action',{},lambda:None)['done'])

if __name__=="__main__": unittest.main()
