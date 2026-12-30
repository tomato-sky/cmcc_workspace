import unittest
from activities.zhengzhou_sign.client import ZhengzhouSignClient, SPEC
from activities.activity_common.base import ActivityError

class Ctx:
    settings = {}
    def __init__(self): self.state = {}
    def state_get(self, key, default=None): return self.state.get(key, default)
    def state_set(self, key, value): self.state[key] = value

class T(unittest.TestCase):
    def test_configure_from_link(self):
        client = ZhengzhouSignClient(Ctx())
        client.perform('configure', {'credential': 'https://example.test/sign?openId=o1&userId=u2&x=3'}, lambda: None)
        self.assertEqual(client.credential(), 'openId=o1&userId=u2')
        self.assertEqual(SPEC['region']['cities'], ('371', '0371'))
    def test_rejects_missing_ids(self):
        client = ZhengzhouSignClient(Ctx())
        with self.assertRaises(ActivityError):
            client.normalize_credential('openId=only')
if __name__ == '__main__': unittest.main()
