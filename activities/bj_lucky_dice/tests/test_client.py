import unittest
from activities.bj_lucky_dice.client import BjLuckyDiceClient, signed_headers, SPEC
class T(unittest.TestCase):
    def test_signed_headers(self):
        key,headers=signed_headers("tok","customPrize")
        self.assertEqual(len(key),16); self.assertIn("leaf",headers); self.assertIn("sign",headers)
    def test_region(self): self.assertEqual(SPEC["region"]["provinces"],("911",))
if __name__=="__main__": unittest.main()
