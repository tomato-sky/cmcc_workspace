import unittest
from activities.fj_xiaoxiaole.client import aes_encode, SPEC
class T(unittest.TestCase):
    def test_encode(self):
        v=aes_encode(12); self.assertGreater(len(v),20)
    def test_region(self): self.assertEqual(SPEC["region"]["label"],"福建移动")
if __name__=="__main__": unittest.main()
