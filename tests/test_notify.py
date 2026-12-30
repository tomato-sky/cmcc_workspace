import unittest
from datetime import datetime, timedelta

from workspace.notify import (
    NotifyService, SHANGHAI, load_dotenv, mask_phone, validate_push_url,
    webhook_payload,
)


class FakeStorage:
    def __init__(self):
        self.data = {}

    def load_activity_data(self, key):
        return self.data.get(key)

    def save_activity_data(self, key, value):
        self.data[key] = value


class NotifyTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.now = datetime(2026, 12, 30, 9, 0, tzinfo=SHANGHAI)

        def poster(url, *, json_body=None, form=None, allow_private=False):
            self.calls.append((url, json_body, form, allow_private))
            return 200, '{}'

        self.poster = poster

    def service(self, environ):
        return NotifyService(storage=FakeStorage(), environ=environ,
                             poster=self.poster, now=lambda: self.now)

    def test_all_channels_payloads(self):
        svc = self.service({
            'LINGXI_NOTIFY_BARK_KEY': 'barkkey123',
            'LINGXI_NOTIFY_SERVERCHAN_SENDKEY': 'SCT123',
            'LINGXI_NOTIFY_PUSHPLUS_TOKEN': 'pptoken',
            'LINGXI_NOTIFY_WEBHOOK_URL': 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=x',
        })
        result = svc.send('标题', '正文', event_key='e1')
        self.assertTrue(result['sent'])
        urls = [c[0] for c in self.calls]
        self.assertIn('https://api.day.app/barkkey123', urls)
        self.assertIn('https://sctapi.ftqq.com/SCT123.send', urls)
        self.assertIn('https://www.pushplus.plus/send', urls)
        webhook = [c for c in self.calls if 'qyapi' in c[0]][0]
        self.assertEqual(webhook[1]['msgtype'], 'markdown')
        # secrets never appear in public status
        status = str(svc.public_status())
        self.assertNotIn('barkkey123', status)
        self.assertNotIn('pptoken', status)

    def test_dedupe_and_failure_merge(self):
        svc = self.service({'LINGXI_NOTIFY_BARK_KEY': 'k'})
        self.assertTrue(svc.notify_failure('13800001111', '签到', '登录失效')['sent'])
        second = svc.notify_failure('13800001111', '签到', '登录失效')
        self.assertEqual(second['reason'], 'deduped')
        self.assertEqual(len(self.calls), 1)
        self.now += timedelta(hours=13)
        self.assertTrue(svc.notify_failure('13800001111', '签到', '登录失效')['sent'])

    def test_daily_report_dedupe_20h(self):
        svc = self.service({'LINGXI_NOTIFY_BARK_KEY': 'k'})
        svc.record_event('13800001111', 'AI豆任务', '余额 10 → 25')
        svc.record_event('13800001111', '领券中心', '已领 0.2元话费券')
        title, body = svc.build_report()
        self.assertIn('138****1111', body)
        self.assertTrue(svc.send_daily_report(force=True)['sent'])
        self.assertEqual(svc.send_daily_report()['reason'], 'deduped')
        self.now += timedelta(hours=21)
        # next day: no events yet, report still sends once
        self.assertTrue(svc.send_daily_report()['sent'])

    def test_disabled_without_channel_and_settings(self):
        svc = self.service({})
        self.assertFalse(svc.enabled())
        self.assertEqual(svc.send('t')['reason'], 'disabled')
        svc2 = self.service({'LINGXI_NOTIFY_BARK_KEY': 'k'})
        svc2.update_settings({'enabled': False, 'report_time': '22:05'})
        self.assertFalse(svc2.enabled())
        self.assertEqual(svc2.report_time(), '22:05')
        with self.assertRaises(ValueError):
            svc2.update_settings({'report_time': '25:00'})

    def test_ssrf_guard(self):
        with self.assertRaises(ValueError):
            validate_push_url('http://127.0.0.1:5500/hook')
        with self.assertRaises(ValueError):
            validate_push_url('https://192.168.1.10/hook')
        self.assertEqual(
            validate_push_url('http://192.168.1.10/hook', allow_private=True),
            'http://192.168.1.10/hook')
        with self.assertRaises(ValueError):
            validate_push_url('ftp://example.com/x')

    def test_webhook_kinds(self):
        self.assertEqual(webhook_payload('auto', 'https://oapi.dingtalk.com/robot/send', 't', 'b')['msgtype'], 'markdown')
        self.assertEqual(webhook_payload('auto', 'https://open.feishu.cn/open-apis/bot/v2/hook/x', 't', 'b')['msg_type'], 'text')
        self.assertEqual(webhook_payload('generic', 'https://example.com/h', 't', 'b')['title'], 't')

    def test_dotenv_and_mask(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, '.env')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write('# comment\nLINGXI_NOTIFY_BARK_KEY=fromfile\nEXISTING=file\n')
            environ = {'EXISTING': 'real'}
            load_dotenv(path, environ)
            self.assertEqual(environ['LINGXI_NOTIFY_BARK_KEY'], 'fromfile')
            self.assertEqual(environ['EXISTING'], 'real')
        self.assertEqual(mask_phone('13800001111'), '138****1111')
        self.assertEqual(mask_phone('账号A'), '账号A')


if __name__ == '__main__':
    unittest.main()
