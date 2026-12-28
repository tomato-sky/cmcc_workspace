"""灵犀口令一体化插件入口：抢资格（猜口令）+ 领红包（发口令）。

- 每周三/周五 08:05：对全部有效账号发「猜口令赢先抢」→ 解析题干与选项 → 本地 AI + 重合度判题 → 作答；
  获得【X月X日】09:50 提前资格后，自动把口令写入发口令任务的 saved_words。
- 每周二/周四（提前场 09:50:00；正常场 10:00:02）：发口令任务用已写入口令的账号直接 8 轮×2s 抢先发送，
  没有口令的账号按官方状态等待/正常场补发。
"""
from __future__ import annotations

import re

from flask import Blueprint, jsonify, render_template, request

try:
    from workspace.ui_assets import render_ui_page
    _RENDER_UI_PAGE = render_ui_page
except Exception:
    _RENDER_UI_PAGE = None

from features.checkin.client import CheckinClient, CheckinError
from features.lingxi.client import exchange_cookie, verify_token

from .client import KoulingClient
from .guess_scheduler import GuessError, GuessScheduler
from .scheduler import KoulingScheduler, SCOPE, clean_message


class _ScopedStorage:
    """把 KoulingScheduler 的 activity_data(scope) 调用映射到活动包自己的存储命名空间。"""

    def __init__(self, storage, fallback_key):
        self.storage = storage
        self.fallback_key = fallback_key

    def _aid(self):
        return getattr(self.storage, "activity_id", None) or self.fallback_key

    def load_activity_data(self, key):
        return self.storage.load_activity_data(self._aid())

    def save_activity_data(self, key, data):
        return self.storage.save_activity_data(self._aid(), data)

    def delete_activity_data(self, key):
        return self.storage.delete_activity_data(self._aid())

    def load_credentials(self, scope, login_id):
        return self.storage.load_credentials(scope, login_id)

    def save_credentials(self, scope, login_id, data):
        return self.storage.save_credentials(scope, login_id, data)

    def delete_credentials(self, login_id=None, scope=None):
        return self.storage.delete_credentials(login_id=login_id, scope=scope)


class _CombinedScheduler:
    def __init__(self, guess, kouling):
        self.guess = guess
        self.kouling = kouling

    def start(self):
        self.kouling.start()
        self.guess.start()

    def stop(self, wait=True):
        self.guess.stop(wait=wait)
        self.kouling.shutdown(wait=wait)


class Controller:
    def __init__(self, app, credentials, accounts, storage):
        self.app = app
        self.deleted = False
        self.cache = app.extensions.get("credential_cache")
        checkin_source = app.extensions.get("checkin_scheduler")
        token_provider = app.extensions.get("lingxi_token_provider")

        def account_list():
            if accounts is not None:
                return accounts()
            return checkin_source.accounts() if checkin_source is not None else []

        def cred_provider(login_id: str):
            if credentials is not None:
                return credentials(login_id)
            return checkin_source.credentials(login_id) if checkin_source is not None else None

        def client_factory(login_id: str) -> KoulingClient:
            provider = lambda: cred_provider(login_id)
            if checkin_source is not None:
                auth = checkin_source.client_factory(provider)
                cache = auth.credential_cache
            else:
                cache = self.cache
                auth = CheckinClient(provider, credential_cache=cache)
            return KoulingClient(
                provider,
                cache,
                auth=auth,
                load_route=lambda: self.kouling.data["route_tags"].get(login_id),
                save_route=lambda state: self.kouling._change(
                    lambda data: data["route_tags"].__setitem__(login_id, state)
                ),
                after_submit=lambda: self.kouling.submitted(login_id),
            )

        def ensure_lingxi_token(login_id: str) -> str:
            if token_provider is not None:
                return token_provider.ensure(login_id)
            snapshot = cred_provider(login_id)
            if not isinstance(snapshot, dict) or not isinstance(snapshot.get("cookie"), str):
                raise CheckinError("共享 APP 登录不可用，请在账号管理重新登录。", "APP_LOGIN_REQUIRED", 401)
            token = exchange_cookie(snapshot["cookie"])
            verify_token(token)
            return token

        def invalidate_lingxi_token(login_id: str, bad_token: str) -> None:
            if token_provider is not None:
                token_provider.invalidate(login_id, bad_token)

        scoped = _ScopedStorage(storage, "lingxi-auto") if storage is not None else None
        self.kouling = KoulingScheduler(
            account_list,
            client_factory,
            ensure_lingxi_token,
            scoped,
            lingxi_token_invalidate=invalidate_lingxi_token,
        )
        self.guess = GuessScheduler(
            app, cred_provider, account_list,
            state_path="/data/lingxi_auto_guess.json",
        )
        self.guess.kouling = self.kouling
        self.scheduler = _CombinedScheduler(self.guess, self.kouling)

    # ---- platform 生命周期接口 ----
    def metadata(self):
        s = self.guess._settings()
        return {"id": "lingxi-auto", "title": "灵犀口令·猜口令+抢红包", "active": True,
                "guess_weekdays": s["weekdays"], "guess_time": s["run_time"]}

    def busy_login(self, login_id):
        return self.kouling.busy_login(login_id)

    def forget(self, login_id):
        try:
            self.kouling.forget(login_id)
        except Exception:
            pass

    def stop(self, wait=True):
        self.scheduler.stop(wait=wait)

    # ---- 页面汇总数据 ----
    def kouling_summary(self):
        ks = self.kouling
        st = ks.status()
        saved_all = ks.data.get("saved_words") or {}
        automatic = ks.data.get("automatic") or {}
        rows = []
        for r in st.get("accounts", []):
            lid = r.get("id")
            sw = saved_all.get(lid) or {}
            obs = r.get("observation") or {}
            recs = r.get("records") or []
            last = recs[-1] if recs else {}
            auto = automatic.get(lid) or {}
            rows.append({
                "id": lid,
                "phone": r.get("phone_masked") or r.get("name") or str(lid)[:8],
                "status": r.get("status"),
                "saved": {"date": sw.get("date"), "word": sw.get("word"), "source": sw.get("source")} if sw else None,
                "obs": {"code": obs.get("code"), "label": obs.get("state_label"),
                        "word": obs.get("word") or obs.get("preview_word"), "queried_at": obs.get("queried_at")},
                "auto": {"date": auto.get("date"), "complete": auto.get("complete"), "code": auto.get("code"),
                         "retry_at": auto.get("retry_at")},
                "last": {"at": last.get("at"), "state": last.get("state"),
                         "message": str(last.get("message") or "")[:160], "code": last.get("code")},
            })
        return {"settings": st.get("settings"), "campaign": st.get("campaign"),
                "warning": st.get("warning"), "server_time": st.get("server_time"), "rows": rows}


def register(app, credentials, accounts, storage):
    controller = Controller(app, credentials, accounts, storage)
    bp = Blueprint(
        "lingxi_auto",
        __name__,
        template_folder="templates",
        static_folder="static",
        static_url_path="/activities/lingxi-auto/static",
    )

    @bp.errorhandler(CheckinError)
    def _err_checkin(error):
        return jsonify(error=clean_message(error), code=error.code), error.status

    @bp.errorhandler(GuessError)
    def _err_guess(error):
        return jsonify(error=str(error), code=error.code), error.status

    @bp.get("/lingxi-auto")
    def page():
        if _RENDER_UI_PAGE is not None:
            return _RENDER_UI_PAGE(
                "lingxi-auto",
                "lingxi_auto.html",
                title="灵犀口令 · 猜口令 + 抢红包 · 本地工具台",
                workspace="lingxi-auto",
                feature="",
            )
        return render_template("lingxi_auto.html")

    @bp.get("/api/lingxi-auto/status")
    def status():
        gs = controller.guess
        return jsonify({"guess": gs.status(), "claim": controller.kouling_summary()})

    @bp.post("/api/lingxi-auto/guess-run")
    def guess_run():
        data = request.get_json(silent=True) or {}
        lid = data.get("id")
        if lid:
            return jsonify(records=[controller.guess.run_account(lid, manual=True)])
        return jsonify(records=controller.guess.run_due(force=True))

    @bp.post("/api/lingxi-auto/guess-answer")
    def guess_answer():
        data = request.get_json(silent=True) or {}
        if not data.get("id"):
            raise GuessError("请指定账号。", "MISSING_ID", 400)
        return jsonify(record=controller.guess.answer_manual(data["id"], data.get("option")))

    @bp.post("/api/lingxi-auto/guess-settings")
    def guess_settings():
        data = request.get_json(silent=True) or {}
        gs = controller.guess
        with gs.lock:
            cur = gs._settings()
            if "enabled" in data:
                cur["enabled"] = bool(data["enabled"])
            if "auto_answer" in data:
                cur["auto_answer"] = bool(data["auto_answer"])
            rt = str(data.get("run_time", cur.get("run_time", "08:05")))[:5]
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", rt):
                raise GuessError("时间格式应为 HH:MM", "INVALID_TIME", 400)
            cur["run_time"] = rt
            if "weekdays" in data and isinstance(data["weekdays"], list):
                cur["weekdays"] = sorted({int(x) % 7 for x in data["weekdays"] if str(x).isdigit()})
            gs.data["settings"] = cur
            gs._save()
        return jsonify(settings=gs._settings())

    @bp.post("/api/lingxi-auto/kouling-run")
    def kouling_run():
        payload = request.get_json(silent=True)
        if (
            not isinstance(payload, dict)
            or payload.get("kind") not in {"refresh", "prepare", "claim", "burst"}
            or (payload.get("id") is not None and not isinstance(payload["id"], str))
            or (payload["kind"] == "refresh" and not payload.get("id"))
        ):
            raise CheckinError("请选择共享账号与有效操作。", "INVALID_OPERATION", 400)
        return jsonify(controller.kouling.queue(payload.get("id"), payload["kind"]))

    @bp.post("/api/lingxi-auto/kouling-settings")
    def kouling_settings():
        return jsonify(controller.kouling.settings(request.get_json(silent=True)))

    app.register_blueprint(bp)
    return controller
