"""北京 E 豆小店 (plus.bj.10086.cn eisp digital member).

Signed JSON envelope (MD5 with the portal's public salt). Queries
Beijing AI-bean points and pending cards, and runs the free-coupon
check once per day when enabled; bean redemption is not automated.
"""
from contextlib import contextmanager
from datetime import datetime
import hashlib
import json
import secrets

from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import big_net_ticket
from recharge.cmcc import APP_UA, SHANGHAI
from workspace.http_transport import RequestException, requests

ENTRY = 'https://plus.bj.10086.cn/eisp-portal/?ver=pro#/smartMall?location=1'
BASE = 'https://plus.bj.10086.cn'
PUBLIC_SALT = 'XqNulm801ZpPW8JJ2SOLhqJdJG6Qa79'

SPEC = {
    'id': 'bj-ebean-shop', 'title': '北京E豆小店', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '查资产+免费发券检查'},
    'default_enabled': True, 'start_time': '08:15', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '北京移动', 'provinces': ('911',)},
    'note': '仅限北京移动号码；查北京AI豆与卡券，每日免费发券检查一次，'
            'AI豆兑换商品不自动下单。',
    'extra_settings': {'free_coupon': ('bool', True, '每日免费发券检查')},
    'own_scopes': (),
}


def envelope(payload, user_id=''):
    timestamp = datetime.now(SHANGHAI).strftime('%Y%m%d%H%M%S') \
        + secrets.token_hex(2)[:3]
    seq = 'eisp' + timestamp + secrets.token_hex(3)[:5]
    body = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
    sign = hashlib.md5(
        ('eisp' + seq + timestamp + user_id + body + PUBLIC_SALT)
        .encode()).hexdigest().upper()
    return {'appId': 'eisp', 'seq': seq, 'timestamp': timestamp,
            'userId': user_id, 'sign': sign, 'body': payload}


def card_count(asset):
    total = 0
    for row in (asset or {}).get('pendingRightsList') or []:
        if isinstance(row, dict) and row.get('unit') == '张':
            try:
                total += int(float(str(row.get('mainTitle') or 0)))
            except ValueError:
                continue
    return total


class BjEbeanShopClient:
    def __init__(self, context):
        self.context = context
        self.session = None
        self.user_id = ''

    @contextmanager
    def connect(self):
        _snapshot, ticket = big_net_ticket(
            self.context, source_id='026056', url=ENTRY)
        session = requests.Session(impersonate='chrome')
        self.session = session
        session.headers.update({'User-Agent': APP_UA,
                                'Referer': BASE + '/eisp-portal/?ver=pro',
                                'Origin': BASE,
                                'Content-Type': 'application/json'})
        try:
            identity = self._post('/eisp/user/v1/getUniMsisdn',
                                  {'jsToken': ticket, 'idType': 2})
            token = identity.get('token') if isinstance(identity, dict) else None
            if not token:
                raise ActivityError('E豆小店未返回登录凭据。', 'UPSTREAM_FORMAT')
            login = self._post('/eisp/user/v1/userLogin',
                               {'loginType': 2, 'token': token,
                                'telecomCheckType': 1})
            if not isinstance(login, dict) \
                    or type(login.get('beijingMobile')) is not bool:
                raise ActivityError('E豆小店登录响应异常。', 'UPSTREAM_FORMAT')
            if not login['beijingMobile']:
                raise ActivityError('当前账号非北京移动号码。', 'INELIGIBLE', 409)
            info = login.get('userInfo') or {}
            self.user_id = str(info.get('userId') or '')
            yield self
        finally:
            session.close()
            self.session = None

    def _post(self, path, payload, *, write=False, before_submit=None):
        if write and before_submit is not None:
            before_submit()
        try:
            response = self.session.post(
                BASE + path, json=envelope(payload, self.user_id),
                timeout=(10, 25), allow_redirects=False)
            value = response.json()
        except (RequestException, ValueError) as error:
            raise ActivityError('请求中断，结果待核实；本次没有自动重发。' if write
                                else '连接E豆小店失败，请稍后重试。',
                                'RESULT_UNCERTAIN' if write else 'UPSTREAM_NETWORK',
                                uncertain=write) from error
        if response.status_code != 200 or not isinstance(value, dict) \
                or str(value.get('code')) != '0':
            raise ActivityError('E豆小店服务未成功。', 'UPSTREAM_REJECTED', 409,
                                uncertain=write)
        return value.get('body') or {}

    def _asset(self):
        return self._post('/eisp/digital-member/v1/queryAsset',
                          {'queryType': 1, 'provinceCode': '100',
                           'requestFromSmartMall': 1})

    def observe(self):
        asset = self._asset()
        today = datetime.now(SHANGHAI).date().isoformat()
        checked = self.context.state_get('free_coupon_date', '') == today
        return {'done': checked, 'eligible': True,
                'summary': f"北京AI豆{asset.get('availablePoints', '—')}",
                'fields': {'北京AI豆': asset.get('availablePoints', '—'),
                           '待领卡券': f'{card_count(asset)}张',
                           '今日免费发券检查': '已查' if checked else '未查'},
                'remaining': None, 'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        before = card_count(self._asset())
        if self.context.settings.get('free_coupon', True):
            result = self._post('/eisp/digital-member/v1/ssoLogin', {},
                                write=True, before_submit=before_submit)
            today = datetime.now(SHANGHAI).date().isoformat()
            self.context.state_set('free_coupon_date', today)
            after = card_count(self._asset())
            if after > before:
                prizes.append({'name': f'免费卡券{after - before}张',
                               'status': '已到账'})
                messages.append(f'免费发券到账{after - before}张')
            else:
                messages.append('免费发券检查完成，暂无新增卡券'
                                if result.get('result') is True
                                else '免费发券检查完成')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '资产已查询。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return BjEbeanShopClient(context)
