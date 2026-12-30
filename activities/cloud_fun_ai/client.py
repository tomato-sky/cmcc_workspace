"""移动云盘·趣玩AI (National_playAI) protocol client.

Protocol facts were reimplemented from the MIT-licensed caiyun project
(3238614968/caiyun): SSO-prepared market session, funai getmodule /
register / lottery / zhangtingLottery endpoints.  Only dialogue tasks that
can be genuinely completed through the local cloud AI assistant are
executed; photo/transcription/image tasks are shown but never faked.
"""
from contextlib import contextmanager
from urllib.parse import quote, urljoin, urlsplit

from activities.activity_common.base import ActivityError
from activities.cloud_tasks.activity import (
    FUNAI_PAGE_MODULE_PATH, FUNAI_TIMED_MODULE_PATH, CloudActivityClient)
from activities.cloud_tasks.ai_helper import CloudAiClient
from features.checkin.client import CheckinError
from workspace.feature_runtime import feature_running
from workspace.http_transport import RequestException

MARKET = 'National_playAI'
SOURCE_ID = '1170'
PAGE_PATH = '/portal/cloudCircle/index.html'
REGISTER_PATH = '/ycloud/funai/api/page/register'
LOTTERY_PATH = '/ycloud/funai/api/page/lottery'
ZHANGTING_PATH = '/ycloud/funai/api/page/zhangtingLottery'
MARKET_UA = ('Mozilla/5.0 (Linux; Android 13; wv) AppleWebKit/537.36 '
             '(KHTML, like Gecko) Version/4.0 Chrome/108.0.5359.128 '
             'Mobile Safari/537.36 MCloudApp/13.2.5 AppLanguage/zh-CN')
CHAT_TASK_IDS = frozenset(('aizhushou', 'lingxiluxian', 'zuowenzhushou'))
NO_CHANCE_WORDS = ('次数不足', '机会不足', '无抽奖', '没有抽奖', '已抽', '今日已',
                   '已达上限', '上限')

SPEC = {
    'id': 'cloud-fun-ai', 'title': '移动云盘·趣玩AI', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '完成AI对话任务', 'draw': '模块抽奖',
                'zhangting': '掌厅每日抽奖'},
    'default_enabled': True, 'start_time': '08:25', 'repeatable': True,
    'start_at': '2026-01-01T00:00:00+08:00',
    'end_at': '2026-12-31T23:59:59+08:00',
    'note': '官方活动期至 2026-12-31；只真实完成 AI 对话类任务，不伪造拍照/转写/图像任务。',
    'extra_settings': {
        'auto_draw': ('bool', True, '自动模块抽奖'),
        'auto_zhangting': ('bool', True, '自动掌厅每日抽奖'),
        'max_draws': ('int', 5, '单次最多模块抽奖次数'),
    },
}


def _complete(task):
    value = task.get('isComplete')
    return value is True or value == 1 or str(value) == '1'


class CloudFunAiClient:
    def __init__(self, context, *, activity_client_factory=None,
                 ai_client_factory=None):
        self.context = context
        self.activity_client_factory = activity_client_factory
        self.ai_client_factory = ai_client_factory
        self.client = None
        self._prepared = False
        self._state = None

    def _recover(self):
        if self.context.app is not None:
            return self.context.app.extensions.get('app_identity_recover')
        return None

    @contextmanager
    def connect(self):
        if self.activity_client_factory is not None:
            self.client = self.activity_client_factory()
        else:
            self.client = CloudActivityClient(
                self.context.provider, self.context.cache, recover=self._recover())
        try:
            with self.client.connect():
                yield self
        except CheckinError as error:
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain) from error
        finally:
            self.client = None
            self._prepared = False

    # -- market session -------------------------------------------------------
    def _headers(self, *, write=False):
        session = self.client.session
        jwt = session.headers.get('jwtToken') or session.cookies.get('jwtToken')
        if not jwt:
            raise ActivityError('云盘活动会话缺少 JWT，请刷新共享账号登录。',
                                'CLOUD_LOGIN_REQUIRED', 401)
        headers = {
            'User-Agent': MARKET_UA, 'Accept': '*/*',
            'Origin': 'https://m.mcloud.139.com',
            'X-Requested-With': 'com.chinamobile.mcloud',
            'Cache-Control': 'no-cache', 'showLoading': 'true',
            'appVersion': '13.2.5.0', 'activityId': MARKET,
            'jwtToken': jwt, 'jwttoken': jwt,
            'Referer': (f'https://m.mcloud.139.com{PAGE_PATH}'
                        f'?path={MARKET}&sourceid={SOURCE_ID}&enableShare=1'),
        }
        if write:
            headers['Content-Type'] = 'application/json'
        return headers

    def _prepare(self):
        if self._prepared:
            return
        if not feature_running():
            raise ActivityError('功能已停止。', 'STOPPED', 409)
        try:
            token = self.client.spec_token(SOURCE_ID)
        except CheckinError as error:
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain) from error
        url = (f'https://m.mcloud.139.com{PAGE_PATH}?path={MARKET}'
               f'&sourceid={SOURCE_ID}&enableShare=1&token={quote(token, safe="")}')
        session = self.client.session
        for _ in range(4):
            try:
                response = session.get(url, headers=self._headers(),
                                       timeout=(10, 25), allow_redirects=False)
            except RequestException as error:
                raise ActivityError('连接趣玩AI活动页失败，请稍后重试。',
                                    'UPSTREAM_NETWORK') from error
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            target = urljoin(url, response.headers.get('location', ''))
            parts = urlsplit(target)
            if parts.scheme != 'https' or parts.netloc != 'm.mcloud.139.com':
                raise ActivityError('趣玩AI活动页跳转到了不受支持的地址，本次已停止。',
                                    'SSO_REDIRECT', 502)
            url = target
        if not 200 <= response.status_code < 300:
            raise ActivityError(f'趣玩AI活动入口 HTTP {response.status_code}。',
                                'UPSTREAM_HTTP')
        self._prepared = True

    def _call(self, method, path, payload=None, *, write=False,
              before_submit=None, _retry=True):
        self._prepare()
        if write and before_submit is not None:
            before_submit()
        try:
            return self.client.market_request(
                method, path, payload, headers=self._headers(write=write))
        except CheckinError as error:
            if not write and _retry and error.code == 'CLOUD_LOGIN_REQUIRED':
                self._prepared = False
                return self._call(method, path, payload, write=False,
                                  _retry=False)
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain or write
                                and error.code in ('UPSTREAM_REJECTED',
                                                   'UPSTREAM_FORMAT')) from error

    # -- state ------------------------------------------------------------------
    @staticmethod
    def _module(value, label):
        if not isinstance(value, dict) or not str(value.get('moduleId') or ''):
            raise ActivityError(f'趣玩AI{label}模块格式异常。',
                                'UPSTREAM_FORMAT', 409)
        tasks = value.get('taskIds') or []
        if not isinstance(tasks, list) or any(not isinstance(t, dict) for t in tasks):
            raise ActivityError(f'趣玩AI{label}任务格式异常。',
                                'UPSTREAM_FORMAT', 409)
        return {**value, 'taskIds': tasks}

    def _load(self):
        module = self._module(self._call(
            'GET', FUNAI_PAGE_MODULE_PATH,
            {'platform': 'android', 'appVersion': '13.2.5'}), '常驻')
        timed, timed_note = [], ''
        try:
            value = self._call('GET', FUNAI_TIMED_MODULE_PATH,
                               {'platform': 'android'})
            if isinstance(value, list):
                timed = [self._module(item, '限时') for item in value
                         if isinstance(item, dict)]
            elif value is not None:
                timed_note = '限时模块格式异常'
        except ActivityError as error:
            if error.code == 'CLOUD_LOGIN_REQUIRED':
                raise
            timed_note = str(error)
        self._state = {'module': module, 'timed': timed,
                       'timed_note': timed_note}
        return self._state

    @staticmethod
    def _chat_pending(module):
        return [t for t in module['taskIds']
                if str(t.get('id')) in CHAT_TASK_IDS and not _complete(t)]

    def observe(self):
        state = self._load()
        module = state['module']
        tasks = module['taskIds']
        done_tasks = [t for t in tasks if _complete(t)]
        pending = [t for t in tasks if not _complete(t)]
        chat_pending = self._chat_pending(module)
        timed_tasks = [t for item in state['timed'] for t in item['taskIds']]
        return {'done': not chat_pending, 'eligible': True,
                'summary': (f"AI对话任务待做{len(chat_pending)}个"
                            if chat_pending else 'AI对话任务已完成'),
                'fields': {
                    '模块': module.get('subtitle') or module['moduleId'],
                    '任务进度': f'{len(done_tasks)}/{len(tasks)}',
                    '待做任务': '、'.join(str(t.get('taskName') or t.get('id'))
                                         for t in pending[:8]) or '—',
                    '可自动完成': '、'.join(str(t.get('taskName') or t.get('id'))
                                           for t in chat_pending) or '—',
                    '限时模块': (f"{len(state['timed'])}个，任务{len(timed_tasks)}个"
                                 if not state['timed_note']
                                 else state['timed_note']),
                    '活动截止': '2026-12-31',
                },
                'remaining': len(chat_pending), 'prizes': []}

    # -- actions ------------------------------------------------------------------
    def _ai_client(self):
        if self.ai_client_factory is not None:
            return self.ai_client_factory()
        return CloudAiClient(self.context.provider, self.context.cache,
                             recover=self._recover())

    def _complete_chat_tasks(self, module, before_submit):
        pending = self._chat_pending(module)
        if not pending:
            return [], []
        messages, skipped = [], []
        ai = self._ai_client()
        try:
            with ai.connect():
                for task in pending:
                    try:
                        self._call('POST', REGISTER_PATH,
                                   {'moduleId': module['moduleId'],
                                    'taskId': task['id']},
                                   write=True, before_submit=before_submit)
                    except ActivityError as error:
                        if not any(word in str(error)
                                   for word in ('已登记', '已完成', '重复')):
                            raise
                    name = str(task.get('taskName') or 'AI助手')
                    try:
                        ai.chat_once(
                            f'趣玩AI活动任务验证：请用一句话介绍{name}能帮我做什么。',
                            before_send=before_submit)
                    except CheckinError as error:
                        if error.uncertain:
                            raise ActivityError(str(error), error.code,
                                                error.status, uncertain=True) from error
                        skipped.append(f'{name}：{error}')
                        continue
                    messages.append(f'{name}对话已完成')
        except CheckinError as error:
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain) from error
        return messages, skipped

    def _draw_module(self, module_id, before_submit, *, manual=False):
        budget = min(5, max(0, int(self.context.settings.get('max_draws', 5))))
        prizes, messages = [], []
        for _ in range(budget):
            try:
                result = self._call('POST', LOTTERY_PATH,
                                    {'moduleId': module_id}, write=True,
                                    before_submit=before_submit)
            except ActivityError as error:
                if any(word in str(error) for word in NO_CHANCE_WORDS):
                    messages.append('模块抽奖机会已用完')
                    break
                if manual and not prizes:
                    raise
                messages.append(f'模块抽奖已停止：{error}')
                break
            if isinstance(result, dict) and result.get('isWin') == 1 \
                    and str(result.get('prizeName') or '').strip():
                prizes.append({'name': str(result['prizeName']),
                               'status': '已中奖'})
            else:
                messages.append('模块抽奖未中奖')
        if prizes:
            messages.insert(0, f'模块抽奖中奖{len(prizes)}次')
        if not budget:
            messages.append('模块抽奖次数设置为0，未抽奖')
        return prizes, messages

    def _draw_zhangting(self, before_submit, *, manual=False):
        try:
            result = self._call('POST', ZHANGTING_PATH,
                                {'isZhangting': True, 'marketName': MARKET},
                                write=True, before_submit=before_submit)
        except ActivityError as error:
            if any(word in str(error) for word in NO_CHANCE_WORDS):
                return [], ['掌厅今日抽奖已完成/无机会']
            if manual:
                raise
            return [], [f'掌厅抽奖已跳过：{error}']
        if isinstance(result, dict) and result.get('isWin') == 1 \
                and str(result.get('prizeName') or '').strip():
            return [{'name': str(result['prizeName']), 'status': '已中奖'}], \
                ['掌厅抽奖中奖']
        return [], ['掌厅抽奖未中奖']

    def perform(self, kind, payload, before_submit):
        state = self._load()
        module = state['module']
        messages, prizes = [], []
        if kind == 'action':
            done, skipped = self._complete_chat_tasks(module, before_submit)
            messages.extend(done)
            messages.extend(skipped)
            if done:
                state = self._load()
                module = state['module']
                still = self._chat_pending(module)
                if still:
                    messages.append('官方完成位待确认：' + '、'.join(
                        str(t.get('taskName') or t.get('id')) for t in still))
            if self.context.settings.get('auto_draw', True):
                drawn, notes = self._draw_module(module['moduleId'], before_submit)
                prizes.extend(drawn)
                messages.extend(notes)
            if self.context.settings.get('auto_zhangting', True):
                drawn, notes = self._draw_zhangting(before_submit)
                prizes.extend(drawn)
                messages.extend(notes)
        elif kind == 'draw':
            drawn, notes = self._draw_module(module['moduleId'], before_submit,
                                             manual=True)
            prizes.extend(drawn)
            messages.extend(notes)
        elif kind == 'zhangting':
            drawn, notes = self._draw_zhangting(before_submit, manual=True)
            prizes.extend(drawn)
            messages.extend(notes)
        observation = self.observe()
        return {'done': observation['done'],
                'message': '；'.join(messages) or 'AI对话任务已完成。',
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return CloudFunAiClient(context)
