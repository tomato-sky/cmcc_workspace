"""评价有礼 (评价得好礼) protocol client.

Entry 1024071116 on qwhdhub/assess with its own session scope so the
account/query + activity/info calls (which carry no activity id and rely
on the server-side session binding) cannot pollute the check-in realm.
Activity is labelled as ending 2026-12-31 with no extension evidence, so
the module ships default-disabled and temporary.
"""
import time

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession

ENTRY = ('https://wx.10086.cn/qwhdhub/assess/1024071116'
         '?A_C_CODE=mbQ0p2z44K&channelId=P00000054182&yx=1182211444')
SCOPE = 'qwhdhub:assess:1024071116'

SPEC = {
    'id': 'rate-gift', 'title': '评价有礼', 'period': 'week', 'auto_kind': 'action',
    'actions': {'action': '满分评价', 'redeem': '兑换话费券'},
    'default_enabled': False, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': '2026-12-31T23:59:59+08:00',
    'note': '活动标注 2026-12-31 结束且无延期证据，默认关闭；确认延期/新一期后'
            '在平台管理开启并更新结束日期。评价币活动结束清零。',
    'extra_settings': {'auto_redeem': ('bool', False, '余额达标自动兑换话费券（默认关）')},
    'own_scopes': (SCOPE,),
}


class RateGiftClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY, scope=SCOPE)
        self._state = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        mark = self.session.call('/assess/markStatus') or {}
        account = self.session.call('/account/query', method='POST') or {}
        info = self.session.call('/activity/info') or {}
        prize_status = self.session.call('/assess/prizeStatus') or {}
        self._state = {'mark': mark, 'account': account,
                       'prizes': info.get('prizes') or [], 'prize_status': prize_status}
        return self._state

    def _redeemable(self, state):
        balance = state['account'].get('balance') or 0
        remain = state['prize_status'].get('remain') or 0
        status_map = state['prize_status'].get('prizeStatusHashMap') or {}
        candidates = []
        for prize in state['prizes']:
            price = prize.get('exchangePrice')
            entry = status_map.get(str(prize.get('id'))) or {}
            if (isinstance(price, (int, float)) and balance >= price and remain > 0
                    and entry.get('stockStatus') and entry.get('chanceStatus')):
                candidates.append(prize)
        candidates.sort(key=lambda p: (0 if '2元话费券' in str(p.get('name', ''))
                                       else 1 if '话费' in str(p.get('name', '')) else 2,
                                       -(p.get('exchangePrice') or 0)))
        return candidates[0] if candidates and '话费' in str(candidates[0].get('name', '')) else None

    def observe(self):
        state = self._load()
        mark, account = state['mark'], state['account']
        evaluated = not mark.get('chance')
        redeemable = self._redeemable(state)
        done = evaluated and (redeemable is None or not self.context.settings.get('auto_redeem'))
        tiers = '、'.join(f"{p.get('name')}({p.get('exchangePrice')}币)"
                          for p in state['prizes'][:6])
        return {
            'done': done, 'eligible': True,
            'summary': ('本周已评价' if evaluated else '本周可满分评价得10币')
                       + (f"，可兑换{redeemable.get('name')}" if redeemable else ''),
            'fields': {'评价币余额': account.get('balance', '—'),
                       '上次评分': mark.get('score', '—'),
                       '本月剩余兑换': state['prize_status'].get('remain', '—'),
                       '兑换档位': tiers or '—'},
            'remaining': state['prize_status'].get('remain'),
            'prizes': [],
        }

    def _redeem(self, before_submit):
        state = self._state or self._load()
        prize = self._redeemable(state)
        if prize is None:
            return None
        self.session.call('/assess/redeem',
                          {'prizeId': prize['id'], 'time': int(time.time() * 1000)},
                          write=True, before_submit=before_submit)
        return prize

    def perform(self, kind, payload, before_submit):
        state = self._state or self._load()
        messages, prizes = [], []
        if kind == 'action' and state['mark'].get('chance'):
            self.session.call('/assess/assess',
                              {'score': 10, 'time': int(time.time() * 1000)},
                              write=True, before_submit=before_submit)
            messages.append('已提交满分评价（+10评价币）')
            state = self._load()
        if kind == 'redeem' or (kind == 'action' and self.context.settings.get('auto_redeem')):
            prize = self._redeem(before_submit)
            if prize is None:
                if kind == 'redeem':
                    raise ActivityError('当前余额/库存/月剩余次数不满足兑换条件。',
                                        'NOT_REDEEMABLE', 409)
            else:
                messages.append(f"已兑换{prize.get('name')}，48小时内到账")
                prizes.append({'name': str(prize.get('name')), 'status': '已兑换'})
        observation = self.observe()
        return {'done': observation['done'], 'message': '；'.join(messages) or '本周已评价，无需重复提交。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return RateGiftClient(context)
