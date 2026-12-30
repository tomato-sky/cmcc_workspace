"""灵犀福利官 daily clock-in client.

Flow (porting plan §4.5): read week record / tier prizes / claimed list
from qwhdhub diyLxWelfareOfficer; if today is not done, ask Lingxi
(type=100, actTag=337) for the clock-in card, extract lingxi_sign_token,
wait the official 5s browse dwell, then finish via diyFinishClockIn
(wx branch) or COC3 insertSignRecord (dev.coc branch), and read back.
Tier coupons (3/5/7 days) are claimed with diyLotterySafely once.
"""
from datetime import datetime
import re
import time

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import (Coc3Session, QwhdSession,
                                               activity_chat_payload, lingxi_chat)
from recharge.cmcc import SHANGHAI

ENTRY = 'https://wx.10086.cn/qwhdhub/qwhdmark/1021122301'
API = '/api/diyLxWelfareOfficer'
WEEKDAYS = ('MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY')
TIERS = ((1, 3), (2, 5), (3, 7))

SPEC = {
    'id': 'lingxi-welfare', 'title': '灵犀福利官', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '今日打卡+领阶梯券'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '今日已打卡不发送灵犀对话；阶梯券达标且未领时自动领取。',
    'extra_settings': {'auto_claim': ('bool', True, '达标自动领阶梯券')},
}


def _find_token(value):
    """Recursively find lingxi_sign_token / sign token in chat cards."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ('lingxi_sign_token', 'lingxiSignToken', 'signToken', 'sign_token') \
                    and isinstance(item, str) and item:
                return item, str(value.get('url') or value.get('linkUrl') or '')
            found = _find_token(item)
            if found[0]:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_token(item)
            if found[0]:
                return found
    elif isinstance(value, str):
        match = re.search(r'lingxi_sign_token=([A-Za-z0-9._\-+/=%]+)', value)
        if match:
            return match.group(1), value
    return '', ''


class LingxiWelfareClient:
    def __init__(self, context, *, chat=None, sleep=time.sleep):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY)
        self.chat = chat or lingxi_chat
        self.sleep = sleep
        self._state = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        week = self.session.call(API + '/diyQueryClockInRecordList', method='POST') or {}
        prizes = self.session.call(API + '/diyQueryAllPrize', method='POST') or []
        claimed = self.session.call(API + '/diyQueryPrizeList', method='POST') or []
        self._state = {'week': week, 'prizes': prizes, 'claimed': claimed}
        return self._state

    @staticmethod
    def _week_days(week):
        rows = week.get('list') or week.get('records') or week.get('week') or []
        if isinstance(rows, dict):
            rows = [rows.get(day) for day in
                    ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')]
        days = []
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, bool):
                days.append(row)
            elif isinstance(row, dict):
                days.append(bool(row.get('clockIn') or row.get('signed')
                                 or row.get('status') in (1, '1', True)))
            else:
                days.append(bool(row))
        return (days + [False] * 7)[:7]

    def observe(self):
        state = self._load()
        days = self._week_days(state['week'])
        today = datetime.now(SHANGHAI).weekday()
        done_days = sum(days)
        claimed = state['claimed'] if isinstance(state['claimed'], list) else []
        return {'done': days[today], 'eligible': True,
                'summary': f"今日{'已打卡' if days[today] else '待打卡'}，本周已打卡{done_days}天",
                'fields': {'本周打卡': ''.join('✓' if d else '·' for d in days),
                           '累计天数': done_days,
                           '已领阶梯券': len(claimed),
                           '阶梯档位': '3/5/7天'},
                'remaining': None,
                'prizes': [{'name': str(c.get('prizeName') or c.get('name') or '阶梯券'),
                            'status': str(c.get('status') or '')}
                           for c in claimed if isinstance(c, dict)]}

    def _clock_in(self, before_submit):
        payload = activity_chat_payload(
            '我要参加【灵犀福利官】活动', act_tag='337',
            p_code='P00000154511', entrance='前置触点-灵犀福利官', env_class='灵犀福利官')
        result = self.chat(self.context, payload, before_send=before_submit)
        token, url = _find_token(result.get('cards')) or ('', '')
        if not token:
            token, url = _find_token(result.get('text', ''))
        if not token:
            raise ActivityError('灵犀未下发福利官打卡入口，请稍后重试或在APP内打卡。',
                                'ENTRY_NOT_FOUND', 409)
        self.sleep(5)
        if 'dev.coc.10086.cn' in url:
            coc = Coc3Session(self.context,
                              entry='https://dev.coc.10086.cn/coc3/canvas/'
                                    'rightsmarket-h5-canvas/online/2026dmycj')
            with coc.connect():
                coc.post('/coc3/coc3-market-activity/cmpp-manage/task/insertSignRecord',
                         {'token': token}, write=True, before_submit=before_submit)
        else:
            channel = WEEKDAYS[datetime.now(SHANGHAI).weekday()] + '_ACTIVITY'
            self.session.call(API + '/diyFinishClockIn?enableSessionTokenTrust=true',
                              {'lxParam': token, 'channelName': channel},
                              method='POST', write=True, before_submit=before_submit)

    def perform(self, kind, payload, before_submit):
        state = self._state or self._load()
        days = self._week_days(state['week'])
        today = datetime.now(SHANGHAI).weekday()
        messages, prizes = [], []
        if not days[today]:
            self._clock_in(before_submit)
            messages.append('今日打卡已提交')
            state = self._load()
            days = self._week_days(state['week'])
            if not days[today]:
                raise ActivityError('打卡提交后周记录未确认今日完成，请查询核对，未重复提交。',
                                    'RESULT_UNCERTAIN', 409, uncertain=True)
            messages.append('周记录已确认今日打卡')
        if self.context.settings.get('auto_claim', True):
            done_days = sum(days)
            claimed_levels = {str(c.get('level')) for c in state['claimed']
                              if isinstance(c, dict)} if isinstance(state['claimed'], list) else set()
            for level, threshold in TIERS:
                if done_days >= threshold and str(level) not in claimed_levels:
                    try:
                        data = self.session.call(API + '/diyLotterySafely',
                                                 {'level': level, 'batchFlag': False},
                                                 method='POST', write=True,
                                                 before_submit=before_submit)
                    except ActivityError as error:
                        if any(word in str(error) for word in ('已领取', '无库存', 'NO_STOCK')):
                            messages.append(f'{threshold}天阶梯券：{error}')
                            continue
                        raise
                    name = ''
                    if isinstance(data, dict):
                        name = str(data.get('prizeName') or data.get('name') or '')
                    prizes.append({'name': name or f'灵犀福利官{threshold}天阶梯券',
                                   'status': '已领取'})
                    messages.append(f'已领{threshold}天阶梯券')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日已打卡，无待领阶梯券。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return LingxiWelfareClient(context)
