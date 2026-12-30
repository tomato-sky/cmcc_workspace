import unittest

from activities.game_center.client import GameCenterClient
class FakeSession:
    def __init__(self): self.calls=[]
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        if path.endswith('getClockInStatus'): return {'signed':False}
        if path=='/diyTask/list/50HQAg0-9YaSW4St7MDT': return [{'taskId':'t1','taskStage':'UNDO','name':'浏览'}]
        return {}
    def diy_tasks(self,c): return self.call('/diyTask/list/'+c)
    def diy_remain(self,c): return {'remainGameVal':25,'remain':3}
class Ctx:
    settings={'auto_draw':False,'max_draws':5}
class T(unittest.TestCase):
    def test_clockin_and_tasks(self):
        c=GameCenterClient.__new__(GameCenterClient); c.context=Ctx(); c.session=FakeSession(); c._state=None
        obs=c.observe(); self.assertEqual(obs['fields']['游戏币余额'],25)
        c.perform('action',{},lambda:None)
        self.assertIn('/api/diySaturdayGame/clockIn',c.session.calls)

if __name__=="__main__": unittest.main()
