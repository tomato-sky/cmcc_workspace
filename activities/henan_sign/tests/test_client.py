import unittest
from activities.henan_sign.client import HenanSignClient, SPEC

class Ctx:
    settings = {}
    def __init__(self): self.state = {}
    def state_get(self, key, default=None): return self.state.get(key, default)
    def state_set(self, key, value): self.state[key] = value

class T(unittest.TestCase):
    def test_configure_extracts_cookie_and_never_echoes(self):
        client = HenanSignClient(Ctx())
        result = client.perform('configure', {'credential': 'a=1; hncmjsSSOCookie=secret-value; b=2'}, lambda: None)
        self.assertNotIn('secret-value', str(result))
        self.assertEqual(client.credential(), 'hncmjsSSOCookie=secret-value')
        self.assertEqual(SPEC['region']['label'], '河南移动')
    def test_unconfigured_observe(self):
        client = HenanSignClient(Ctx())
        self.assertIn('待配置', client.observe()['summary'])
if __name__ == '__main__': unittest.main()
