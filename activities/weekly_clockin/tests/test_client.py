import unittest
from activities.activity_common.clients import DiyActivityClient
class FakeSession:
    def __init__(self): self.tasks=[{'taskId':'t1','taskStage':'UNDO','name':'打卡'}]; self.calls=[]
    def diy_config(self,aid): return {'elements':[{'componentName':'taskGroup','elementId':'c1'}],
                                      'play_methods':[],'rules':'规则'}
    def diy_tasks(self,c): return list(self.tasks)
    def call(self,path,body=None,*,method='GET',write=False,before_submit=None,**kw):
        self.calls.append(path)
        if write and before_submit: before_submit()
        self.tasks=[{'taskId':'t1','taskStage':'DONE','name':'打卡'}]; return {}
class T(unittest.TestCase):
    def test_discover_and_finish(self):
        c=DiyActivityClient.__new__(DiyActivityClient)
        c.context=None; c.activity_id='1126095600'; c.auto_draw=False
        c.session=FakeSession(); c._config=None; c._components=None
        self.assertFalse(c.observe()['done'])
        self.assertTrue(c.perform('action',{},lambda:None)['done'])
if __name__=='__main__': unittest.main()
