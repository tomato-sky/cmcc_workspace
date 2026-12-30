import unittest
from activities.ai_try.client import SPEC, make_client
class T(unittest.TestCase):
    def test_spec(self):
        self.assertEqual(SPEC['id'],'ai-try')
        self.assertIn('draw',SPEC['actions'])
if __name__=='__main__': unittest.main()
