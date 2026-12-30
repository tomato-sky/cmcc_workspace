import copy
import json
import unittest
from contextlib import contextmanager

from features.coupons.voucher import (
    VoucherCenter, claimable, classify, decode_packet, encode_packet,
)
from workspace.http_transport import requests


POOL = [
    {'batchID': 'free1', 'cardName': '0.2元话费券', 'cardInfo': '无门槛使用',
     'couponValue': '0.2', 'unitName': '元', 'obtainEffTime': '20260101000000',
     'obtainExpTime': '20271231235959', 'userObtainNum': '0'},
    {'batchID': 'paid1', 'cardName': '5GB通用流量业务券', 'cardInfo': '订购后生效',
     'couponValue': '5', 'unitName': 'GB', 'obtainEffTime': '', 'obtainExpTime': '',
     'userObtainNum': '0'},
    {'batchID': 'thr1', 'cardName': '首充50元送50元', 'cardInfo': '需充值',
     'couponValue': '50', 'unitName': '元', 'obtainEffTime': '', 'obtainExpTime': '',
     'userObtainNum': '0'},
    {'batchID': 'done1', 'cardName': '1元话费券', 'cardInfo': '无门槛',
     'couponValue': '1', 'unitName': '元', 'obtainEffTime': '', 'obtainExpTime': '',
     'userObtainNum': '1'},
    {'batchID': 'free2', 'cardName': '500MB流量日包券', 'cardInfo': '免费领取',
     'couponValue': '500', 'unitName': 'MB', 'obtainEffTime': '', 'obtainExpTime': '',
     'userObtainNum': '0'},
]


class MemoryStorage:
    def __init__(self):
        self.values = {}

    def load_activity_data(self, key):
        return copy.deepcopy(self.values.get(key))

    def save_activity_data(self, key, value):
        self.values[key] = copy.deepcopy(value)


class FakeResponse:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload

    def json(self):
        return self._payload


class FakeHttp:
    def __init__(self, pool, receive_codes=None, network_fail=()):
        self.pool = copy.deepcopy(pool)
        self.receive_codes = receive_codes or {}
        self.network_fail = set(network_fail)
        self.received = []

    def post(self, url, json=None, headers=None, timeout=None, allow_redirects=None):
        if 'couponQry' in url:
            body = {'busiData': [{'batchInfo': self.pool}]}
            return FakeResponse({'retCode': '000000',
                                 'data': {'outParam': encode_packet(body)}})
        if 'couponReceive' in url:
            in_param = json_module_loads(decode_packet(json['inParam']))
            batch_id = in_param['batchID']
            self.received.append(batch_id)
            if batch_id in self.network_fail:
                # server actually claimed it, response lost
                for row in self.pool:
                    if row['batchID'] == batch_id:
                        row['userObtainNum'] = '1'
                raise requests.RequestsError('lost')
            code = self.receive_codes.get(batch_id, '000000')
            if code == '000000':
                for row in self.pool:
                    if row['batchID'] == batch_id:
                        row['userObtainNum'] = '1'
            return FakeResponse({'retCode': code, 'retMsg': ''})
        raise AssertionError(url)


def json_module_loads(text):
    return json.loads(text)


class FakeClient:
    def __init__(self, http):
        self.http = http

    @contextmanager
    def _session(self):
        yield self.http, {'number': '13800001111', 'province': '100'}, lambda: None


class VoucherTests(unittest.TestCase):
    def center(self, http, storage=None):
        return VoucherCenter(lambda _id: {}, storage=storage or MemoryStorage(),
                             client_factory=lambda _id: FakeClient(http))

    def test_packet_roundtrip(self):
        self.assertEqual(decode_packet(encode_packet('13800001111')), '13800001111')
        self.assertEqual(json.loads(decode_packet(encode_packet({'a': '券'}))), {'a': '券'})

    def test_classify_and_claimable(self):
        rows = [{'name': r['cardName'], 'info': r['cardInfo']} for r in POOL]
        self.assertEqual([classify(r) for r in rows],
                         ['free', 'paid', 'threshold', 'free', 'free'])
        from features.coupons.voucher import _row
        ready = claimable([_row(r) for r in POOL])
        self.assertEqual([r['batch_id'] for r in ready], ['free1', 'free2'])

    def test_probe_annotates_states(self):
        result = self.center(FakeHttp(POOL)).probe('a')
        self.assertEqual((result['total'], result['ready']), (5, 2))
        states = {i['batch_id']: i['state'] for i in result['items']}
        self.assertEqual(states, {'free1': 'ready', 'paid1': 'paid', 'thr1': 'threshold',
                                  'done1': 'claimed', 'free2': 'ready'})

    def test_claim_only_free_and_idempotent(self):
        http = FakeHttp(POOL)
        center = self.center(http)
        result = center.claim('a')
        self.assertEqual([c['batch_id'] for c in result['claimed']], ['free1', 'free2'])
        self.assertEqual(http.received, ['free1', 'free2'])
        again = center.claim('a')
        self.assertEqual(again['claimed'], [])
        self.assertEqual(http.received, ['free1', 'free2'])

    def test_already_claimed_code_skips(self):
        http = FakeHttp(POOL, receive_codes={'free1': '060209'})
        result = self.center(http).claim('a')
        self.assertEqual([c['batch_id'] for c in result['claimed']], ['free2'])
        self.assertIn('free1', result['skipped'])

    def test_network_uncertain_verified_by_requery_not_replay(self):
        http = FakeHttp(POOL, network_fail={'free1'})
        result = self.center(http).claim('a')
        self.assertEqual({c['batch_id'] for c in result['claimed']}, {'free1', 'free2'})
        self.assertEqual(result['uncertain'], [])
        self.assertEqual(http.received.count('free1'), 1)


if __name__ == '__main__':
    unittest.main()
