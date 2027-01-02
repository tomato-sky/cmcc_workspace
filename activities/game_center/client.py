"""周六游戏中心 protocol client (qwhdhub DIY 1126086939).

Daily clock-in + free token tasks earn game coins; drawing costs
10 coins and is gated to Saturday 12:00+ (expanded prize pool), stopping
on the first NOT_WON so coins are not burned into an empty pool.
"""
from datetime import datetime

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession, finish_diy_tasks
from recharge.cmcc import SHANGHAI

ENTRY = 'https://wx.10086.cn/qwhdhub/diy-client/1126086939?A_C_CODE=pXMkQhEmZ7&channelId=P00000119581'
COMPONENT = '50HQAg0-9YaSW4St7MDT'
SECKILL_COMPONENT = '50E3cC0-lD5Gw0gMrrZ9'
# Saturday seckill sessions (10:00/12:00/14:00), 10 coins each; each
# session carries its own lottery activity id.
SECKILL_SESSIONS = {10: 1026082965, 12: 1726082940, 14: 1826082943}

SPEC = {
    'id': 'game-center', 'title': '周六游戏中心', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '打卡+代币任务', 'draw': '游戏币抽奖', 'seckill': '周六秒杀场'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    # Morning run completes clock-in/tasks and marks the day completed;
    # without this window the Saturday-noon auto draw would never fire.
    'second_run': {'weekdays': (5,), 'time': '12:00', 'setting': 'auto_draw'},
    'max_attempts': 4,
    'start_at': None, 'end_at': None,
    'note': '抽奖10游戏币/次，仅周六12:00后自动抽，未中即停；周六10/12/14点另有秒杀场（10币/次，手动参与）；游戏币31天周期清零。',
    'extra_settings': {'auto_draw': ('bool', True, '周六12:00后自动抽奖'),
                       'max_draws': ('int', 5, '单次最多抽奖次数')},
}


class GameCenterClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY)
        self._state = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        clock = self.session.call('/api/diySaturdayGame/getClockInStatus', method='POST') or {}
        remain = self.session.diy_remain(COMPONENT) or {}
        tasks = self.session.diy_tasks(COMPONENT)
        self._state = {'clock': clock, 'remain': remain, 'tasks': tasks}
        return self._state

    @staticmethod
    def _signed(state):
        clock = state['clock']
        return bool(clock.get('signed')) or '已签到' in str(clock.get('message', ''))

    def observe(self):
        state = self._load()
        undo = [t for t in state['tasks'] if isinstance(t, dict) and t.get('taskStage') == 'UNDO']
        coins = state['remain'].get('remainGameVal')
        return {
            'done': self._signed(state) and not undo, 'eligible': True,
            'summary': f"今日{'已打卡' if self._signed(state) else '待打卡'}，待做任务{len(undo)}个",
            'fields': {'游戏币余额': coins if coins is not None else '—',
                       '剩余可抽上限': state['remain'].get('remain', '—'),
                       '可抽次数(10币/次)': (coins // 10 if isinstance(coins, int) else '—')},
            'remaining': state['remain'].get('remain'), 'prizes': [],
        }

    def _draw(self, before_submit):
        now = datetime.now(SHANGHAI)
        if not (now.weekday() == 5 and now.hour >= 12):
            return [], '未到周六12:00抽奖窗口，只攒币不抽。'
        state = self._load()
        coins = state['remain'].get('remainGameVal') or 0
        cap = state['remain'].get('remain')
        budget = coins // 10 if isinstance(coins, int) else 0
        if isinstance(cap, int):
            budget = min(budget, cap)
        budget = min(budget, max(0, int(self.context.settings.get('max_draws', 5))))
        prizes = []
        for _ in range(budget):
            try:
                data = self.session.diy_draw(COMPONENT, before_submit=before_submit)
            except ActivityError as error:
                if error.code == 'NOT_WON':
                    prizes.append({'name': '未中奖', 'status': '已抽'})
                    break
                raise
            rows = data if isinstance(data, list) else []
            name = rows[0].get('prizeName') if rows and isinstance(rows[0], dict) else ''
            if not name:
                prizes.append({'name': '未中奖', 'status': '已抽'})
                break
            prizes.append({'name': str(name), 'status': '已中奖'})
        return prizes, (f'已抽{len(prizes)}次' if prizes else '游戏币不足10个，未抽奖。')

    def _seckill(self, before_submit):
        now = datetime.now(SHANGHAI)
        hour = next((h for h in SECKILL_SESSIONS
                     if now.weekday() == 5 and h <= now.hour < h + 1), None)
        if hour is None:
            return [], '当前不在周六10/12/14点秒杀场次内，未提交。'
        state = self._load()
        coins = state['remain'].get('remainGameVal') or 0
        if not isinstance(coins, int) or coins < 10:
            return [], '游戏币不足10个，未参与秒杀。'
        coupons = self.session.call(
            '/diyLottery/querySeckillCoupons',
            {'componentId': SECKILL_COMPONENT,
             'activityId': SECKILL_SESSIONS[hour]}, method='POST') or []
        coupon = next((c for c in coupons if isinstance(c, dict)
                       and c.get('id') is not None), None)
        if coupon is None:
            return [], '官方未下发本场秒杀奖品，未提交。'
        try:
            data = self.session.call('/api/seckill/lotterySafely', {
                'componentId': SECKILL_COMPONENT, 'prizeCode': coupon['id'],
                'activityId': SECKILL_SESSIONS[hour],
            }, method='POST', write=True, before_submit=before_submit)
        except ActivityError as error:
            if error.code == 'NOT_WON' or '未中' in str(error):
                return [], f'{hour}:00秒杀未中奖，已停止。'
            raise
        name = ''
        if isinstance(data, dict):
            name = str(data.get('prizeName') or '')
        elif isinstance(data, list) and data and isinstance(data[0], dict):
            name = str(data[0].get('prizeName') or '')
        name = name or str(coupon.get('name') or '奖品')
        return [{'name': name, 'status': '已中奖'}], f'{hour}:00秒杀抽中{name}'

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        if kind == 'action':
            state = self._state or self._load()
            if not self._signed(state):
                try:
                    self.session.call('/api/diySaturdayGame/clockIn', method='POST',
                                      write=True, before_submit=before_submit)
                    messages.append('每日打卡完成')
                except ActivityError as error:
                    if '已签' not in str(error):
                        raise
                    messages.append('官方确认今日已打卡')
            done, left = finish_diy_tasks(self.session, COMPONENT, before_submit=before_submit)
            if done:
                messages.append(f'已完成{done}个代币任务')
            if left:
                messages.append(f'仍有{len(left)}个任务待官方确认/需手动完成')
            if self.context.settings.get('auto_draw'):
                drawn, note = self._draw(before_submit)
                prizes.extend(p for p in drawn if p['name'] != '未中奖')
                if drawn:
                    messages.append(note)
        elif kind == 'draw':
            drawn, note = self._draw(before_submit)
            prizes.extend(p for p in drawn if p['name'] != '未中奖')
            messages.append(note)
        elif kind == 'seckill':
            won, note = self._seckill(before_submit)
            prizes.extend(won)
            messages.append(note)
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日已完成。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return GameCenterClient(context)
