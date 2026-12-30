"""移动爱家年末狂欢季 (qwhdhub DIY 1126126012, flip-card draw).

Browse tasks finish through the open task gateway (getOneTaskInfo ->
openFinish); business tasks (broadband booking/renewal/speed-up) need
real orders and are never performed. Earned chances are claimed from
the tmp cache, then flipped via queryCoupons + lotterySafely with the
activity's lottery id. The season was announced to 2026-12-30, so the
module ships enabled only inside that window and stops itself after.
"""
import time

from activities.activity_common.base import ActivityError
from activities.activity_common.clients import QwhdSession

ENTRY = ('https://wx.10086.cn/qwhdhub/diy-client/1126126012'
         '?A_C_CODE=Fhn1Sgmhlj&yx=1620740001&channelId=P00000118781')
COMPONENT = 'YhHD5Q0-63BDgsyj7trp'
LOTTERY_ACTIVITY_ID = 2026120901

SPEC = {
    'id': 'aim-family', 'title': '移动爱家年末狂欢季', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '做任务+翻卡', 'draw': '翻卡抽奖'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': '2026-12-30T23:59:59+08:00',
    'note': '年末活动至2026-12-30；宽带预约/续约/提速等办理类任务不代做。',
    'extra_settings': {'auto_draw': ('bool', True, '自动翻卡抽奖')},
}


class AimFamilyClient:
    def __init__(self, context):
        self.context = context
        self.session = QwhdSession(context, entry=ENTRY)
        self._state = None

    def connect(self):
        return self.session.connect()

    def _load(self):
        tasks = self.session.diy_tasks(COMPONENT)
        remain = self.session.diy_remain(COMPONENT) or {}
        self._state = {'tasks': [t for t in tasks if isinstance(t, dict)],
                       'remain': remain if isinstance(remain, dict) else {}}
        return self._state

    @staticmethod
    def _todo(state):
        return [t for t in state['tasks'] if t.get('taskStage') == 'UNDO']

    def observe(self):
        state = self._load()
        todo = self._todo(state)
        auto = [t for t in todo if t.get('type') != 'business']
        remain = state['remain'].get('remain')
        return {'done': not auto and not remain, 'eligible': True,
                'summary': f'翻卡机会{remain or 0}次，待做免费任务{len(auto)}个',
                'fields': {'翻卡剩余次数': remain if remain is not None else '—',
                           '保底次数': state['remain'].get('winRemain', '—'),
                           '办理类任务(不代做)': len(todo) - len(auto)},
                'remaining': remain, 'prizes': []}

    def _finish_task(self, task, before_submit):
        info = self.session.call(
            '/api/open/_pub/task/getOneTaskInfo',
            {'jtToken': task.get('param')}, method='POST',
            write=True, before_submit=before_submit) or {}
        token = info.get('cToken') if isinstance(info, dict) else None
        if not token:
            return False
        scan = info.get('scanTime')
        if isinstance(scan, (int, float)) and 0 < scan <= 30:
            time.sleep(scan)
        self.session.call('/api/open/_pub/task/openFinish',
                          {'cToken': token}, method='POST',
                          write=True, before_submit=before_submit)
        return True

    def _flip(self, before_submit):
        prizes, messages = [], []
        state = self._load()
        remain = state['remain'].get('remain') or 0
        for _ in range(min(remain, 10)):
            coupons = self.session.call(
                '/diyLottery/queryCoupons', {'componentId': COMPONENT},
                method='POST') or []
            coupon = next((c for c in coupons if isinstance(c, dict)
                           and c.get('id') is not None), None)
            if coupon is None:
                messages.append('官方未下发可翻奖品，已停止')
                break
            try:
                data = self.session.call('/diyLottery/lotterySafely', {
                    'componentId': COMPONENT, 'prizeCode': coupon['id'],
                    'activityId': LOTTERY_ACTIVITY_ID,
                }, method='POST', write=True, before_submit=before_submit)
            except ActivityError as error:
                if error.code == 'NOT_WON' or '未中' in str(error):
                    messages.append('翻卡未中奖，已停止')
                    break
                raise
            name = ''
            if isinstance(data, dict):
                name = str(data.get('prizeName') or '')
            elif isinstance(data, list) and data and isinstance(data[0], dict):
                name = str(data[0].get('prizeName') or '')
            name = name or str(coupon.get('name') or '奖品')
            prizes.append({'name': name, 'status': '已中奖'})
            messages.append(f'翻卡抽中{name}')
            state = self._load()
            if not (state['remain'].get('remain') or 0):
                break
        return prizes, messages

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        if kind == 'action':
            state = self._state or self._load()
            done = 0
            for task in self._todo(state):
                if task.get('type') == 'business':
                    continue
                try:
                    if self._finish_task(task, before_submit):
                        done += 1
                except ActivityError as error:
                    if error.uncertain:
                        raise
                    messages.append('一个浏览任务未通过官方确认，已跳过')
            if done:
                messages.append(f'已完成{done}个免费任务')
            try:
                self.session.call('/diyTask/queryTmpCache',
                                  {'type': 'auto_prize'}, method='POST',
                                  write=True, before_submit=before_submit)
            except ActivityError as error:
                if error.uncertain:
                    raise
            if self.context.settings.get('auto_draw', True):
                flipped, notes = self._flip(before_submit)
                prizes.extend(flipped)
                messages.extend(notes)
        elif kind == 'draw':
            flipped, notes = self._flip(before_submit)
            prizes.extend(flipped)
            messages.extend(notes)
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '本期已完成。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return AimFamilyClient(context)
