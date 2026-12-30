import unittest
from activities.bj_ebean_shop.client import envelope, card_count, SPEC
class T(unittest.TestCase):
    def test_envelope_sign(self):
        e=envelope({"a":1},"u1"); self.assertEqual(e["appId"],"eisp"); self.assertEqual(len(e["sign"]),32)
    def test_cards(self):
        self.assertEqual(card_count({"pendingRightsList":[{"unit":"张","mainTitle":"2"},{"unit":"元","mainTitle":"5"}]}),2)
if __name__=="__main__": unittest.main()
