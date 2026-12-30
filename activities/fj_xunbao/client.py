"""福建环闽寻宝记 (bass-commonAreaServer/H5Api/hmxb)."""
from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import FJ_ORIGIN, FujianBassSession

BASE = '/bass-commonAreaServer/H5Api/hmxb'
SPEC = {
    'id': 'fj-xunbao', 'title': '福建环闽寻宝', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '做任务+投骰寻宝'},
    'default_enabled': True, 'start_time': '08:20', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '福建移动', 'provinces': ('591',)},
    'note': '仅限福建移动号码；任务得骰子、投骰寻宝、奖品自动领取，'
            '好友助力不自报。',
    'extra_settings': {}, 'own_scopes': (),
}


class FjXunbaoClient:
    def __init__(self, context):
        self.context = context
        self.session = FujianBassSession(
            context, app_id=0,
            referer=FJ_ORIGIN + '/bass-activityH5/pages/nationalDay2026/index')

    def connect(self):
        return self.session.connect()

    def _init(self):
        return self.session.post(BASE + '/activity/init', {},
                                 accept_codes=('7013',)) or {}

    def observe(self):
        status = self.session.post(BASE + '/activity/status', {},
                                   accept_codes=('7013',)) or {}
        init = self._init()
        return {'done': not init.get('canRoll'), 'eligible': True,
                'summary': f"骰子{init.get('diceBalance', '—')}个",
                'fields': {'骰子余额': init.get('diceBalance', '—'),
                           '当前位置': init.get('currentSeq', '—'),
                           '活动期次': status.get('activityPeriod', '—')},
                'remaining': init.get('diceBalance'), 'prizes': []}

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        tasks = self.session.post(BASE + '/task/list', {}) or {}
        rows = tasks.get('tasks') if isinstance(tasks, dict) else tasks
        reported = 0
        for task in rows or []:
            if not isinstance(task, dict) or str(task.get('status')) == '1':
                continue
            code = str(task.get('taskCode') or '')
            if code in ('TASK_1501',):  # friend assist: never self-report
                continue
            if code == 'TASK_1502':
                try:
                    self.session.get(
                        '/bass-cultivateGameServer/sign/openNotice')
                except ActivityError:
                    continue
            try:
                self.session.post(BASE + '/task/report', {'taskCode': code},
                                  write=True, before_submit=before_submit)
                reported += 1
            except ActivityError as error:
                if error.uncertain:
                    raise
        if reported:
            messages.append(f'上报任务{reported}个')
        records = self.session.post(BASE + '/prize/list',
                                    {'page': 1, 'size': 50}) or {}
        rows = records.get('records') if isinstance(records, dict) else records
        for row in rows or []:
            if isinstance(row, dict) and str(row.get('status')) == '0':
                try:
                    self.session.post(BASE + '/prize/claim',
                                      {'recordNo': row.get('recordNo')},
                                      write=True, before_submit=before_submit)
                    if row.get('prizeName'):
                        prizes.append({'name': str(row['prizeName']),
                                       'status': '已领取'})
                except ActivityError as error:
                    if error.uncertain:
                        raise
        rolled = 0
        for _ in range(30):
            init = self._init()
            if init.get('treasureClaimRequired'):
                data = self.session.post(BASE + '/treasure/open', {},
                                         write=True,
                                         before_submit=before_submit) or {}
                if data.get('prizeName'):
                    prizes.append({'name': str(data['prizeName']),
                                   'status': '已领取'})
                    messages.append('开宝箱：' + str(data['prizeName']))
                continue
            if not init.get('canRoll') or not int(init.get('diceBalance') or 0):
                break
            data = self.session.post(BASE + '/dice/roll', {}, write=True,
                                     before_submit=before_submit) or {}
            rolled += 1
            for move in data.get('moves') or []:
                if isinstance(move, dict):
                    for prize in move.get('prizes') or []:
                        if isinstance(prize, dict) and prize.get('prizeName'):
                            prizes.append({'name': str(prize['prizeName']),
                                           'status': '已中奖'})
        if rolled:
            messages.append(f'投骰{rolled}次')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日无骰子可投。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return FjXunbaoClient(context)
