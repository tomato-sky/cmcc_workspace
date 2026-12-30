import unittest
from activities.bj_traffic_more.client import BjTrafficMoreClient, SPEC
class Ctx: settings={}
class T(unittest.TestCase):
    def test_observe_fields(self):
        c=BjTrafficMoreClient.__new__(BjTrafficMoreClient); c.context=Ctx()
        c._data={"resultCode":"00","dou":"12.5","renwuLL":"10","renwuState":"01","yiJieState":"00","erJieState":"01","historyReward":{"20261201000000":"一阶奖励2GB"}}
        o=c.observe(); self.assertTrue(o["done"]); self.assertIn("12.5GB",o["fields"]["本月活动用量"])
if __name__=="__main__": unittest.main()
