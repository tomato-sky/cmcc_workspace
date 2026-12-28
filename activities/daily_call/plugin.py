"""APP打电话领话费 · 可发现、可移除的活动路由。"""
from flask import Blueprint, jsonify, render_template, request

try:
    from workspace.ui_assets import render_ui_page
except ImportError:
    render_ui_page = None
from .client import DailyCallClient, DailyCallError
from .scheduler import DailyCallScheduler, SCOPE


class Controller:
    def __init__(self, credentials, accounts, storage, cache, *, executor=None, recover=None):
        self.deleted = False
        self.cache = cache
        self.scheduler = DailyCallScheduler(
            credentials, accounts, storage=storage, executor=executor,
            # 换票与 APP 拨号确认会话恢复统一走账号管理保活凭据
            client_factory=lambda provider, store: DailyCallClient(
                provider, store, credential_cache=cache, app_session_recover=recover))

    def metadata(self):
        return self.scheduler.metadata()

    def busy_login(self, login_id):
        return self.scheduler.busy_login(login_id)

    def forget(self, login_id):
        self.scheduler.forget(login_id)
        try:
            self.cache.forget(login_id, scope=SCOPE)  # 仅作废本活动的换票令牌，不影响其他功能
        except TypeError:
            self.cache.forget(login_id)

    def stop(self, wait=True):
        self.scheduler.shutdown(wait=wait)


def register(app, credentials, accounts, storage):
    controller = Controller(credentials, accounts, storage, app.extensions['credential_cache'],
                            executor=app.extensions.get('regular_executor'),
                            recover=app.extensions.get('app_identity_recover'))
    blueprint = Blueprint('daily_call', __name__, template_folder='templates', static_folder='static',
                          static_url_path='/activities/daily-call/static')

    @blueprint.before_request
    def available():
        if controller.deleted:
            raise DailyCallError('该活动已永久移除。', 'PLATFORM_DELETED', 410)

    @blueprint.errorhandler(DailyCallError)
    def error_handler(error):
        return jsonify(error=str(error), code=error.code), error.status

    @blueprint.get('/daily-call')
    def page():
        if render_ui_page is None:
            return render_template('daily_call.html')
        return render_ui_page(
            'daily-call',
            'daily_call.html',
            title='APP打电话领话费 · 本地工具台',
            workspace='daily-call',
            feature='daily-call',
        )

    @blueprint.get('/api/daily-call/status')
    def status():
        return jsonify(controller.scheduler.status(request.args.get('month')))

    @blueprint.get('/api/daily-call/meta')
    def metadata():
        return jsonify(controller.metadata())

    @blueprint.post('/api/daily-call/settings')
    def settings():
        return jsonify(controller.scheduler.update_settings(request.get_json(silent=True)))

    @blueprint.post('/api/daily-call/refresh')
    def refresh():
        return jsonify(controller.scheduler.refresh())

    @blueprint.post('/api/daily-call/run')
    def run():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise DailyCallError('请提交账号及操作。', 'INVALID_OPERATION', 400)
        return jsonify(controller.scheduler.run(payload.get('id'), payload.get('kind', 'refresh')))

    app.register_blueprint(blueprint)
    return controller
