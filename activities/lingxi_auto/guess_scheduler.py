"""灵犀猜口令调度器（自包含版，供 lingxi-auto 插件使用）。"""
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

def _default_state_path() -> Path:
    # NAS Docker 里 LINGXI_DATA_DIR=/data（旧数据卷文件位置不变）；
    # 源码运行时跟随统一数据目录，不能写死 /data 导致保存时 500。
    return Path(os.environ.get("LINGXI_DATA_DIR") or "/data") / "lingxi_auto_guess.json"


DEFAULT_STATE_PATH = _default_state_path()
SH = timezone(timedelta(hours=8))
KEYWORD = "猜口令赢先抢"
DEFAULT_SETTINGS = {"enabled": True, "run_time": "08:05", "weekdays": [2, 4], "auto_answer": True}
LOG = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(SH)


class GuessError(Exception):
    def __init__(self, message, code="GUESS_ERROR", status=400):
        super().__init__(message)
        self.code = code
        self.status = status


class GuessScheduler:
    def __init__(self, app, credentials, accounts, storage=None, state_path=None):
        self.app = app
        self.credentials = credentials
        self.accounts = accounts
        self.storage = storage
        self.state_path = Path(state_path) if state_path else _default_state_path()
        self.kouling = None  # 合并插件注入的 KoulingScheduler，用于写入提前口令
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.data = self._load()

    # ---------- storage ----------
    def _load(self):
        # 入口只校验一次：旧数据卷的缺字段/旧形状在这里归一化，
        # 后面的 status/metadata/设置保存不再逐处判空或因类型不符 500。
        try:
            raw = json.loads(self.state_path.read_text("utf-8"))
        except (OSError, ValueError):
            raw = None
        if not isinstance(raw, dict):
            return {"settings": dict(DEFAULT_SETTINGS), "days": {}, "log": []}
        settings = raw.get("settings")
        days = {}
        if isinstance(raw.get("days"), dict):
            for date, per_account in raw["days"].items():
                if not isinstance(per_account, dict):
                    continue
                records = {}
                for lid, rec in per_account.items():
                    if not isinstance(rec, dict):
                        continue
                    rec = dict(rec)
                    options = rec.get("options")
                    rec["options"] = [
                        {"txt": str(o.get("txt") or ""), "return_txt": str(o.get("return_txt") or "")}
                        for o in options if isinstance(o, dict)
                    ] if isinstance(options, list) else []
                    if not isinstance(rec.get("early"), dict):
                        rec.pop("early", None)
                    records[lid] = rec
                days[date] = records
        log = [item for item in raw["log"] if isinstance(item, dict)] \
            if isinstance(raw.get("log"), list) else []
        return {
            "settings": dict(settings) if isinstance(settings, dict) else dict(DEFAULT_SETTINGS),
            "days": days,
            "log": log,
        }

    def _save(self):
        tmp = self.state_path.with_suffix(".tmp")
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), "utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.state_path)
        except OSError as exc:
            raise GuessError("猜口令状态保存失败：%s" % str(exc)[:120], "STATE_SAVE_FAILED", 500) from exc

    # ---------- helpers ----------
    def _settings(self):
        raw = self.data.get("settings")
        s = {**DEFAULT_SETTINGS, **(raw if isinstance(raw, dict) else {})}
        for key in ("enabled", "auto_answer"):
            if not isinstance(s.get(key), bool):
                s[key] = DEFAULT_SETTINGS[key]
        if not isinstance(s.get("run_time"), str) or not re.fullmatch(
                r"(?:[01]\d|2[0-3]):[0-5]\d", s["run_time"]):
            s["run_time"] = DEFAULT_SETTINGS["run_time"]
        days = s.get("weekdays")
        weekdays = sorted({
            int(d) % 7 for d in days
            if (isinstance(d, int) and not isinstance(d, bool))
            or (isinstance(d, str) and d.isdigit())
        }) if isinstance(days, list) else []
        s["weekdays"] = weekdays or list(DEFAULT_SETTINGS["weekdays"])
        return s

    def _log(self, text):
        with self.lock:
            self.data.setdefault("log", []).insert(0, {"at": _now().isoformat(timespec="seconds"), "text": str(text)[:240]})
            del self.data["log"][60:]

    def _targets(self):
        """返回 [(login_id, phone_masked)]（只含有有效凭据的账号）。"""
        out, seen = [], set()
        try:
            items = list(self.accounts() or [])
        except Exception:
            items = []
        for a in items:
            lid = a.get("id") if isinstance(a, dict) else getattr(a, "id", None)
            if not lid or lid in seen:
                continue
            seen.add(lid)
            try:
                snap = self.credentials(lid)
            except Exception:
                snap = None
            if not snap:
                continue
            phone = str(snap.get("phone") or "")
            masked = (phone[:3] + "****" + phone[-4:]) if len(phone) == 11 else str(
                a.get("phone") if isinstance(a, dict) else phone)
            out.append((lid, masked))
        return out

    def _token(self, lid):
        provider = self.app.extensions.get("lingxi_token_provider")
        if provider is None:
            raise GuessError("灵犀凭据服务不可用", "LINGXI_TOKEN_UNAVAILABLE", 503)
        try:
            tok = provider.ensure(lid)
        except Exception as exc:
            raise GuessError("获取灵犀登录凭据失败：%s" % str(exc)[:80], "LINGXI_AUTH_FAILED", 401)
        if not isinstance(tok, str) or not tok.strip():
            raise GuessError("灵犀登录凭据为空", "LINGXI_AUTH_FAILED", 401)
        return tok

    def _chat_once(self, lid, text):
        """给灵犀发一条消息，返回 {'text':..., 'options':[{txt,return_txt}], 'auth_error':bool, 'http':int}。"""
        from . import chat_client as kc

        token = self._token(lid)
        sess = kc.requests.Session(impersonate="chrome")
        resp = None
        texts, options = [], []
        auth_error = False
        try:
            payload = kc.build_chat_payload(text)
            resp = sess.post(kc.CHAT_URL, json=payload, headers={
                "Content-Type": "application/json", "Accept": "text/event-stream", "authToken": token,
                "sdkAppkey": kc.SDK_APPKEY, "Origin": "https://wx.10086.cn/", "Referer": "https://wx.10086.cn/",
                "Cache-Control": "no-cache"}, timeout=(10, 90), http_version=kc.CurlHttpVersion.V1_1,
                allow_redirects=False, stream=True)
            if resp.status_code in (401, 403):
                auth_error = True
                return {"text": "", "options": [], "auth_error": True, "http": resp.status_code}
            if resp.status_code != 200:
                raise GuessError("灵犀聊天服务返回 HTTP %s" % resp.status_code, "CHAT_HTTP", 502)
            for _ev, raw in kc.parse_sse(kc.chat_lines(resp)):
                if raw.strip() == "[DONE]":
                    break
                try:
                    item = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(item, dict):
                    continue
                if str(item.get("code")) in ("401", "403"):
                    auth_error = True
                    break
                d = item.get("data")
                if not isinstance(d, dict):
                    continue
                t = d.get("type")
                if t == "Txt" and isinstance(d.get("content"), str):
                    texts.append(d["content"])
                elif t == "Bubble":
                    c = d.get("content") or {}
                    if isinstance(c, dict) and str(c.get("barType")) == "4":
                        txt = str(c.get("txt") or "").strip()
                        if txt:
                            options.append({"txt": txt,
                                            "return_txt": str(c.get("returnTxt") or ("口令是" + txt))})
        except GuessError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GuessError("灵犀聊天请求异常：%s" % str(exc)[:80], "CHAT_ERROR", 502)
        finally:
            try:
                if resp is not None:
                    resp.close()
            except Exception:
                pass
            try:
                sess.close()
            except Exception:
                pass
        return {"text": "".join(texts).strip(), "options": options, "auth_error": auth_error, "http": 200}

    def _chat(self, lid, text, retry_auth=True):
        res = self._chat_once(lid, text)
        if res.get("auth_error") and retry_auth:
            # 灵犀 token 过期：作废后重新换一张再试一次
            try:
                provider = self.app.extensions.get("lingxi_token_provider")
                old = self._token(lid)
                if provider is not None:
                    provider.invalidate(lid, old)
            except Exception:
                pass
            res = self._chat_once(lid, text)
        if res.get("auth_error"):
            raise GuessError("灵犀鉴权失败（401），请检查该账号灵犀登录态", "LINGXI_AUTH_FAILED", 401)
        return res

    @staticmethod
    def _rank_options(clue, options):
        """按与题干的重合度给选项排序，返回 [(idx, score)] 降序。"""
        def score(opt):
            txt = opt.get("txt") or ""
            chars = {ch for ch in txt if ch.strip()}
            s = sum(clue.count(ch) for ch in chars)
            s += sum(2 for i in range(len(txt) - 1) if txt[i:i + 2] in clue)
            return s
        ranked = sorted(((i, score(o)) for i, o in enumerate(options)), key=lambda x: (-x[1], x[0]))
        return ranked

    @classmethod
    def _pick_option(cls, clue, options):
        return cls._rank_options(clue, options)[0][0]

    def _llm_pick(self, clue, options):
        """调用本地 LLM 网关做语义选择，返回选项序号；不可用/解析失败返回 None。"""
        try:
            cfg = json.loads((self.state_path.parent / "lingxi_guess_llm.json").read_text("utf-8"))
            url = str(cfg.get("url") or "").rstrip("/") + "/chat/completions"
            key = str(cfg.get("apiKey") or "")
            model = str(cfg.get("model") or "")
            if not url.startswith("http") or not key or not model:
                return None
        except Exception:
            return None
        letters = "ABCD"
        opts_txt = "\n".join("%s. %s" % (letters[i], o.get("txt", "")) for i, o in enumerate(options))
        sys_prompt = ("你是灵犀口令红包猜口令游戏的玩家。根据题干从候选口令里选出正确口令。"
                      "规则：正确口令紧扣题干中最具体、反复出现的关键特征（食材/味道/功效相关的吉祥短语）；"
                      "干扰项常把题干的泛词和“选择/好选择”等凑在一起。只输出一个选项字母 A/B/C/D，不要解释。")
        try:
            from workspace.http_transport import requests as R
            r = R.post(url, json={
                "model": model,
                "messages": [{"role": "system", "content": sys_prompt},
                             {"role": "user", "content": "题干：%s\n%s" % (clue, opts_txt)}],
                "temperature": 0.1,
            }, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
               timeout=(10, 45), impersonate="chrome")
            if r.status_code != 200:
                return None
            content = str(((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
        except Exception:
            return None
        m = re.search(r"[A-Da-d]", content)
        if m:
            idx = letters.find(m.group(0).upper())
            if 0 <= idx < len(options):
                return idx
        for i, o in enumerate(options):
            if o.get("txt") and o["txt"] in content:
                return i
        return None

    def _push_early_word(self, lid, word, reply):
        """猜口令获得【X月X日】09:50 提前资格后，把口令写入灵犀口令红包(saved_words) 供当天 09:50 抢先发送。"""
        m = re.search(r"【\s*(\d{1,2})月(\d{1,2})日\s*】", reply or "")
        if not m or not isinstance(word, str) or not word.strip():
            return {"ok": False, "error": "未识别资格日期或口令为空"}
        now = _now()
        try:
            target = now.replace(month=int(m.group(1)), day=int(m.group(2)), hour=9, minute=50, second=0, microsecond=0)
            if target.date() < now.date():
                target = target.replace(year=now.year + 1)
        except ValueError:
            return {"ok": False, "error": "资格日期解析失败"}
        date_str = target.date().isoformat()
        try:
            ks = getattr(self, "kouling", None)
            if ks is None:
                pm = self.app.extensions.get("platform_manager")
                entry = (getattr(pm, "platforms", {}) or {}).get("lingxi-kouling") or {}
                ctl = entry.get("controller") if isinstance(entry, dict) else None
                ks = getattr(ctl, "scheduler", None)
            if ks is None:
                return {"ok": False, "error": "发口令调度器未就绪"}
            cid = (ks.data.get("campaign") or {}).get("component_id") or "t63LH70-QYFyKtXCizCF"
            payload = {"date": date_str, "word": word.strip(), "code": "EARLY_GUESS", "component_id": cid,
                       "baseline_ids": [], "fetched_at": now.isoformat(), "token_ready": True,
                       "source": "lingxi-guess", "qualified_reply": (reply or "")[:200]}
            with ks.lock:
                ks._change(lambda data: data.setdefault("saved_words", {}).__setitem__(lid, payload))
            return {"ok": True, "date": date_str, "word": word.strip()}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "%s: %s" % (type(exc).__name__, str(exc)[:100])}

    def _decide(self, clue, options):
        """综合“语义(LLM) + 题干重合度”决定答案；不确定返回 (None, meta) 转人工。"""
        ranked = self._rank_options(clue, options)
        heur, top_score = ranked[0]
        margin = top_score - ranked[1][1] if len(ranked) > 1 else top_score
        llm = self._llm_pick(clue, options)
        meta = {"heuristic": heur, "margin": margin, "llm": llm, "scores": [x[1] for x in ranked]}
        if len(options) == 1:
            return 0, meta
        # 本地模型网关可用时：以 AI 语义判断为准（拿不准就交给 AI）
        if llm is not None:
            meta["agree"] = (llm == heur)
            return llm, meta
        # 模型网关不可用时才退回纯重合度，且必须分差明显，否则转人工
        if margin >= 2:
            return heur, meta
        return None, meta

    # ---------- core ----------
    def run_account(self, lid, *, manual=False):
        today = _now().date().isoformat()
        with self.lock:
            if not manual:
                if lid in (self.data["days"].get(today) or {}):
                    return self.data["days"][today][lid]
            rec = {"id": lid, "date": today, "status": "running", "clue": "", "options": [], "answer": "",
                   "reply": "", "qualified": False, "error": "", "at": _now().isoformat(timespec="seconds")}
            self.data.setdefault("days", {}).setdefault(today, {})[lid] = rec
            self._save()
        try:
            res = self._chat(lid, KEYWORD)
            clue, options = res["text"], res["options"]
            rec["clue"], rec["options"] = clue[:500], options
            if not options:
                rec["reply"] = clue[:400]
                if "资格" in clue and ("已锁定" in clue or "已获得" in clue):
                    rec["status"] = "qualified"
                    rec["qualified"] = True
                else:
                    rec["status"] = "no_option"
            else:
                decided, meta = self._decide(clue, options)
                rec["decide"] = meta
                rec["scores"] = meta.get("scores")
                auto_ok = bool(self._settings().get("auto_answer", True)) and decided is not None
                if not auto_ok:
                    # LLM 与重合度不一致或都拿不准：宁可不猜，等人在插件页手动点选项（每日仅 1 次机会）
                    rec["status"] = "pending"
                    rec["reply"] = ("自动判题不确定（重合度最高=%s 分差=%s，LLM=%s），未自动作答，请手动选择。"
                                    % (meta.get("heuristic"), meta.get("margin"), meta.get("llm")))
                else:
                    rec["pick"] = decided
                    answer = options[decided]["return_txt"]
                    rec["answer"] = answer
                    ans_res = self._chat(lid, answer)
                    reply = ans_res.get("text", "")
                    rec["reply"] = reply[:400]
                    qualified = ("太准" in reply) or ("已获得" in reply and "资格" in reply)
                    rec["qualified"] = qualified
                    rec["status"] = "qualified" if qualified else "answered"
                    if qualified:
                        rec["early"] = self._push_early_word(lid, options[decided]["txt"], reply)
        except GuessError as exc:
            rec["status"] = "error"
            rec["error"] = str(exc)[:200]
        except Exception as exc:  # noqa: BLE001
            rec["status"] = "error"
            rec["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:160])
        rec["updated_at"] = _now().isoformat(timespec="seconds")
        with self.lock:
            self._save()
        return rec

    def answer_manual(self, lid, option):
        """手动指定选项作答（option 为选项序号 0/1 或文本）。"""
        today = _now().date().isoformat()
        with self.lock:
            rec = (self.data["days"].get(today) or {}).get(lid)
        if not rec or not rec.get("options"):
            raise GuessError("今天该账号还没有题目，请先执行参与。", "NO_QUESTION", 409)
        opts = rec["options"]
        if isinstance(option, int) or (isinstance(option, str) and option.isdigit()):
            idx = int(option)
            if not 0 <= idx < len(opts):
                raise GuessError("无效选项。", "INVALID_OPTION", 400)
        else:
            idx = next((i for i, o in enumerate(opts) if o.get("txt") == option), None)
            if idx is None:
                raise GuessError("无效选项。", "INVALID_OPTION", 400)
        answer = opts[idx].get("return_txt") or ("口令是" + opts[idx].get("txt"))
        try:
            res = self._chat(lid, answer)
            reply = res.get("text", "")
        except GuessError as exc:
            raise
        with self.lock:
            rec = self.data["days"][today][lid]
            rec["answer"] = answer
            rec["pick"] = idx
            rec["reply"] = reply[:400]
            rec["qualified"] = ("太准" in reply) or ("已获得" in reply and "资格" in reply)
            rec["status"] = "qualified" if rec["qualified"] else "answered"
            if rec["qualified"]:
                rec["early"] = self._push_early_word(lid, opts[idx]["txt"], reply)
            rec["updated_at"] = _now().isoformat(timespec="seconds")
            self._save()
        return rec

    def run_due(self, force=False):
        s = self._settings()
        now = _now()
        if not force:
            if not s["enabled"]:
                return []
            if now.weekday() not in s["weekdays"]:
                return []
            if now.strftime("%H:%M") < s["run_time"]:
                return []
        today = now.date().isoformat()
        rows = []
        for lid, masked in self._targets():
            with self.lock:
                rec = (self.data["days"].get(today) or {}).get(lid)
            if rec and not force and not rec.get("error"):
                continue
            rec = self.run_account(lid, manual=force)
            rec["phone"] = masked
            rows.append(rec)
        if rows:
            self._log("参与完成 %d 个账号：%s" % (len(rows), "，".join(
                "%s=%s" % (r.get("phone") or r["id"][:6], r["status"]) for r in rows)))
        return rows

    # ---------- thread --------
    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._loop, name="lingxi-guess", daemon=True)
        self.thread.start()

    def _loop(self):
        # 启动后晚几秒再检查，避开主服务初始化
        if self.stop_event.wait(8):
            return
        while not self.stop_event.is_set():
            try:
                self.run_due(force=False)
            except Exception:  # noqa: BLE001
                LOG.exception("lingxi guess tick failed")
            self.stop_event.wait(20)

    def stop(self, wait=True):
        self.stop_event.set()
        if wait and self.thread and self.thread.is_alive():
            self.thread.join(timeout=5)

    # ---------- misc ----------
    def busy_login(self, login_id):
        return False

    def forget(self, login_id):
        return None

    def status(self):
        now = _now()
        today = now.date().isoformat()
        with self.lock:
            days = self.data.get("days") or {}
            today_recs = dict(days.get(today) or {})
            recent = []
            for d in sorted(days, reverse=True)[:7]:
                for lid, rec in (days[d] or {}).items():
                    recent.append({**{k: rec.get(k) for k in ("id", "date", "status", "qualified", "answer", "error")},
                                   "phone": rec.get("phone", "")})
            log = list(self.data.get("log") or [])[:30]
            settings = self._settings()
        rows = []
        for lid, masked in self._targets():
            rec = today_recs.get(lid) or {}
            rows.append({"id": lid, "phone": masked, "date": today, **{k: rec.get(k) for k in (
                "status", "qualified", "clue", "options", "answer", "reply", "error", "updated_at", "early")}})
        return {"today": today, "weekday": now.weekday(), "now": now.strftime("%Y-%m-%d %H:%M:%S"),
                "is_run_day": now.weekday() in settings["weekdays"], "is_activity_day": now.weekday() in (1, 3),
                "settings": settings, "rows": rows, "recent": recent[:30], "log": log}


