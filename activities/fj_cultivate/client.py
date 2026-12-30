"""福建养成游戏 (wap.fj.10086.cn bass-cultivateGameServer)."""
from activities.activity_common.base import ActivityError
from activities.activity_common.provincial import FJ_ORIGIN, FujianBassSession

BASE = '/bass-cultivateGameServer'
SPEC = {
    'id': 'fj-cultivate', 'title': '福建养成游戏', 'period': 'day',
    'auto_kind': 'action', 'actions': {'action': '签到+领饲料+投喂升阶'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'region': {'label': '福建移动', 'provinces': ('591',)},
    'note': '仅限福建移动号码；签到、每日饲料、投喂升阶与阶段开奖自动完成，'
            '邀请任务不代做。',
    'extra_settings': {'auto_feed': ('bool', True, '自动投喂升阶')},
    'own_scopes': (),
}


class FjCultivateClient:
    def __init__(self, context):
        self.context = context
        self.session = FujianBassSession(
            context, app_id=0, referer=FJ_ORIGIN + '/bass-feedPrizeH5/?ch=jituan_02')

    def connect(self):
        return self.session.connect()

    def observe(self):
        index = self.session.get(BASE + '/index/getIndexInfo') or {}
        sign = self.session.get(BASE + '/sign/getSignInfo') or {}
        signed = sign.get('todaySign') in (True, 1, '1')
        return {'done': signed, 'eligible': True,
                'summary': '今日已签到' if signed else '今日未签到',
                'fields': {'饲料余量': index.get('fodderSurplus', '—'),
                           '今日投喂': index.get('feedCountToday', '—'),
                           '今日签到': '已签' if signed else '未签'},
                'remaining': None, 'prizes': []}

    def _try(self, path, before_submit, *, method='GET', accept=()):
        try:
            return self.session.call(path, method=method, write=True,
                                     before_submit=before_submit,
                                     accept_codes=accept)
        except ActivityError as error:
            if error.uncertain:
                raise
            return None

    def perform(self, kind, payload, before_submit):
        messages, prizes = [], []
        sign = self.session.get(BASE + '/sign/getSignInfo') or {}
        if sign.get('todaySign') not in (True, 1, '1') \
                and sign.get('openSignTime') is not False:
            data = self._try(BASE + '/sign/doSign', before_submit)
            if data is not None:
                messages.append(f"签到领饲料{(data or {}).get('fodder', '')}")
        daily = self.session.get(BASE + '/index/getDailyReceiveTask') or {}
        if isinstance(daily, dict) and daily.get('taskStatus') == 'UN_DO':
            if self._try(BASE + '/index/dailyReceive', before_submit,
                         accept=('1504',)) is not None:
                messages.append('领每日饲料')
        nxt = self.session.get(BASE + '/index/getNextReceiveTask') or {}
        if isinstance(nxt, dict) and nxt.get('taskStatus') == 'COMPLETED':
            if self._try(BASE + '/index/nextReceive', before_submit,
                         accept=('1503',)) is not None:
                messages.append('领投喂累计饲料')
        for _ in range(5):
            meet = self.session.get(BASE + '/index/getMeetTask',
                                    accept_codes=('1606',)) or {}
            rows = meet.get('taskDtoList') if isinstance(meet, dict) else None
            ready = [r for r in rows or [] if isinstance(r, dict)
                     and r.get('taskStatus') == 'COMPLETED']
            if not ready:
                break
            if self._try(BASE + '/index/doMeet', before_submit) is None:
                break
            messages.append('领轮次饲料')
        tasks = self.session.get(BASE + '/task/getUserTasks') or []
        if isinstance(tasks, dict):
            tasks = tasks.get('list') or tasks.get('tasks') or []
        done_tasks = 0
        for task in tasks:
            if not isinstance(task, dict):
                continue
            if str(task.get('taskStatus')) in ('COMPLETED', 'RECEIVED', 'DONE'):
                continue
            if str(task.get('completeType') or '') not in ('VISIT', 'APP_VISIT'):
                continue
            url = task.get('taskUrls') or task.get('taskUrl') or ''
            if isinstance(url, str) and url.startswith('https://'):
                try:
                    self.session.session.get(url, timeout=(10, 25))
                except Exception:
                    pass
            if self._try(BASE + f"/task/doTask/{task.get('id')}",
                         before_submit, method='POST') is not None:
                done_tasks += 1
        if done_tasks:
            messages.append(f'完成浏览任务{done_tasks}个')
        if self.context.settings.get('auto_feed', True):
            fed = 0
            for _ in range(40):
                stage = self.session.get(BASE + '/stage/getUserStageInfo') or {}
                if str(stage.get('status')) == '1':
                    data = self._try(BASE + '/stage/receiveStagePrize',
                                     before_submit)
                    prize = ((data or {}).get('prizeDto') or {}).get('prizeName')
                    if prize:
                        prizes.append({'name': str(prize), 'status': '已领取'})
                        messages.append('阶段开奖：' + str(prize))
                    break
                index = self.session.get(BASE + '/index/getIndexInfo') or {}
                if int(index.get('fodderSurplus') or 0) < 250:
                    break
                if self._try(BASE + '/stage/batchFeed', before_submit,
                             accept=('133',)) is None:
                    break
                fed += 1
            if fed:
                messages.append(f'投喂{fed}次')
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or '今日无可自动完成项。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return FjCultivateClient(context)
