import base64
import json
import os
import re
import secrets
import sys
import threading
import time


from . import builtin_templates as builtin
from . import cmcc_crypto
from . import cmcc_http_pool as http_pool

try:
    from curl_cffi import requests as cf_requests
except Exception:
    cf_requests = None

HERE = os.path.dirname(os.path.abspath(__file__))
JSON_DIRNAME = "json"
# 整合版：身份/配额状态必须落工作站数据目录，由适配层 configure_paths() 注入；
# 未配置时默认项目外 ~/.local/share/LingxiWorkspace/data/cmcc12，绝不写项目目录。
JSON_DIR = os.path.join(os.path.expanduser("~"), ".local", "share",
                        "LingxiWorkspace", "data", "cmcc12")
DEVICE_FILE = os.path.join(JSON_DIR, "cmcc_server_device.json")
IDENTITY_FILE = os.path.join(JSON_DIR, "cmcc_identities.json")
TOMBSTONE_FILE = os.path.join(JSON_DIR, "cmcc_identity_tombstones.json")
QUOTA_FILE = os.path.join(JSON_DIR, "cmcc_xk_quota.json")
ACCOUNT_FILES = ("cmcc_accounts_sms_server.json", "cmcc_accounts_sms_legacy.json")

# 身份池文件（当前身份/身份列表/配额/墓碑）是全局共享状态：所有读写经此锁串行化，
# 避免多账号并发发码时配额与当前身份互相覆盖。单账号发码→登录的身份一致性由
# 适配层捕获 ident 快照并显式传入 send_code/login 保证，不依赖全局当前身份。
POOL_LOCK = threading.RLock()


def configure_paths(data_dir):
    """把身份池状态目录指向工作站数据目录下的 cmcc12 子目录（权限 700）。"""
    global JSON_DIR, DEVICE_FILE, IDENTITY_FILE, TOMBSTONE_FILE, QUOTA_FILE
    JSON_DIR = os.path.join(str(data_dir), "cmcc12")
    os.makedirs(JSON_DIR, mode=0o700, exist_ok=True)
    try:
        os.chmod(JSON_DIR, 0o700)
    except OSError:
        pass
    DEVICE_FILE = os.path.join(JSON_DIR, "cmcc_server_device.json")
    IDENTITY_FILE = os.path.join(JSON_DIR, "cmcc_identities.json")
    TOMBSTONE_FILE = os.path.join(JSON_DIR, "cmcc_identity_tombstones.json")
    QUOTA_FILE = os.path.join(JSON_DIR, "cmcc_xk_quota.json")
    return JSON_DIR


def _write_private_json(path, data):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.tmp-%d-%s" % (path, os.getpid(), os.urandom(6).hex())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


TOP_FIELDS = ("xk", "imei", "sb", "sn", "sp", "sv", "cv", "nt", "xc", "cid", "ctid")


XK_LEN = 72


XC_KNOWN_BAD = ("A2300", "A2301", "A2302", "A2309", "A2312", "A2319", "A2331",
                "A2400", "A2500", "A2000", "C2000", "A2211", "A2233")


KNOWN_DEVICE_PROFILES = (
    ("A2320", "Xiaomi",  "M2011K2C", "1080x2255", "12", "3"),
    ("A2360", "vivo",    "V2302A",   "1260x2800", "15", "5"),
    ("A2222", "HONOR",   "MAA-AN00", "1200x2543", "16", "5"),
)


def _valid_xc(xc):
    return bool(re.match(r"^[A-Z]\d{4}$", str(xc or "").strip().upper()))


def _known_bad_xc(xc):
    return str(xc or "").strip().upper() in XC_KNOWN_BAD


REGISTERED_IDENTITIES = {
    "iphone": {
        "label": "内置 iOS 设备",
        "xk": "4ec0049f59d8df947e0a83caf177987e816bfc9067e0e061d251dd027efcda5292f629a9",
        "with_devtoken": False,
    },
}
DEFAULT_IDENTITY = "iphone"


RETIRED_XKS = {
    str(builtin.XK or ""): "内置安卓设备",
}


def _retired_xk(xk):
    return str(xk or "") in RETIRED_XKS


PHONE_APP_XK = "REDACTED_PHONE_APP_XK"

UA_APP = ('okhttp/3.14.9 ChinaMobile/12.5.6 '
          '(Linux; Android 12; M2011K2C)')


def _builtin_fingerprint():
    t = builtin.BODIES["three_net"]
    s = builtin.BODIES["send_code"]
    return {
        "imei": t["imei"], "sb": t["sb"], "sn": t["sn"], "sp": t["sp"],
        "sv": t["sv"], "cv": t["cv"], "nt": t["nt"], "xc": t["xc"],
        "cid": t["cid"], "ctid": t["ctid"],
        "ak": t.get("ak", ""),
        "devToken": t["reqBody"]["devToken"],
        "pageUrl": s["reqBody"]["pageUrl"],
    }


def _iphone_identity():
    base = _builtin_fingerprint()
    spec = REGISTERED_IDENTITIES["iphone"]
    base.update({
        "xk": spec["xk"],
        "origin": "registered-iphone",
        "pool_key": "iphone",
        "with_devtoken": False,
        "devToken": "",
        "label": spec["label"],
        "key": "iphone",
    })
    return base


def build_identity(pool_key=None):
    key = str(pool_key or DEFAULT_IDENTITY)
    if key == "iphone":
        return _iphone_identity()
    if key == "har":
        saved = load_har_identities()
        if saved:
            return saved[0]
        raise ValueError("还没有导入过任何 HAR 身份，请先上传抓包 HAR")
    if key in REGISTERED_IDENTITIES:
        return build_identity(key)
    raise ValueError("未知身份类型：%r" % key)


def load_tombstones():
    if not os.path.exists(TOMBSTONE_FILE):
        return {}
    try:
        with open(TOMBSTONE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_tombstones(data):
    try:
        _write_private_json(TOMBSTONE_FILE, data)
    except Exception:
        pass
    return data


def _tombstoned_keys():
    return set(load_tombstones().keys())


def _identity_key_of(item):
    key = str(item.get("key") or "")
    if key:
        return key
    xk = str(item.get("xk") or "")
    return ("har:" + xk[:10]) if xk else ""


def load_har_identities():
    tomb = _tombstoned_keys()
    items = []
    seen = set()
    if os.path.exists(IDENTITY_FILE):
        try:
            with open(IDENTITY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                for d in data:
                    if isinstance(d, dict) and d.get("xk"):
                        if _identity_key_of(d) in tomb:
                            continue
                        if _retired_xk(d.get("xk")):
                            continue
                        items.append(d)
                        seen.add(str(d.get("xk")))
        except Exception:
            pass

    for extra in _har_identities_from_accounts():
        xk = str(extra.get("xk"))
        if xk in seen:
            continue
        if _identity_key_of(extra) in tomb:
            continue
        if _retired_xk(xk):
            continue
        seen.add(xk)
        items.append(extra)

    return items


def _har_identities_from_accounts():
    out = []
    by_xk = {}
    for fname in ACCOUNT_FILES:
        path = os.path.join(JSON_DIR, fname)
        if not os.path.exists(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        for acct in (data or {}).get("accounts") or []:
            dev = acct.get("device") or {}
            if not isinstance(dev, dict):
                continue
            xk = str(dev.get("xk") or "")
            if not xk:
                continue
            rb = dev.get("reqBody") or {}
            ident = {
                "xk": xk,
                "imei": dev.get("imei") or rb.get("imei") or "",
                "sb": dev.get("sb") or "",
                "sn": dev.get("sn") or "",
                "sp": dev.get("sp") or "",
                "sv": dev.get("sv") or "",
                "cv": dev.get("cv") or "",
                "nt": dev.get("nt") or "",
                "xc": dev.get("xc") or "",
                "ak": dev.get("ak") or "",
                "cid": dev.get("cid") or "",
                "ctid": dev.get("ctid") or "",
                "devToken": dev.get("devToken") or rb.get("devToken") or "",
                "pageUrl": dev.get("pageUrl") or rb.get("pageUrl") or "CT00033",
                "origin": "har-import",
                "pool_key": "har",
                "with_devtoken": bool(dev.get("devToken") or rb.get("devToken")),
                "label": dev.get("label") or ("HAR 导入设备 · %s %s"
                                              % (dev.get("sb") or "?", dev.get("sn") or "?")),
                "key": dev.get("key") or ("har:" + xk[:10]),
                "imported_at": dev.get("imported_at") or acct.get("updated_at") or "",
            }
            old = by_xk.get(xk)
            if old is None or (not old.get("devToken") and ident["devToken"]):
                ident["bound_phone"] = acct.get("phone") or ""
                by_xk[xk] = ident
    out = list(by_xk.values())
    out.sort(key=lambda x: x.get("imported_at") or "", reverse=True)
    tomb = _tombstoned_keys()
    if tomb:
        out = [i for i in out if _identity_key_of(i) not in tomb]
    out = [i for i in out if not _retired_xk(i.get("xk"))]
    return out


def save_har_identities(items):
    _write_private_json(IDENTITY_FILE, items)
    return items


def list_identities():
    out = []
    for key, spec in REGISTERED_IDENTITIES.items():
        ident = build_identity(key)
        out.append({
            "key": key,
            "label": spec["label"],
            "xk_mask": (ident["xk"][:10] + "…" + ident["xk"][-6:]),
            "with_devtoken": ident["with_devtoken"],
            "xc": ident["xc"],
            "source": "builtin",
            "phone_app_collision": ident["xk"] == PHONE_APP_XK,
            "deletable": False,
            "_xk_full": ident["xk"],
        })
    for item in load_har_identities():
        xk = str(item.get("xk") or "")
        is_synth = item.get("origin") == "synthetic"
        out.append({
            "key": item.get("key") or ("har:" + xk[:10]),
            "label": item.get("label") or ("HAR 导入设备 · %s %s"
                                           % (item.get("sb") or "?", item.get("sn") or "?")),
            "xk_mask": (xk[:10] + "…" + xk[-6:]) if len(xk) > 20 else xk,
            "with_devtoken": bool(item.get("with_devtoken")),
            "xc": item.get("xc", ""),
            "source": "synthetic" if is_synth else "har",
            "imported_at": item.get("imported_at", ""),
            "bound_phone": item.get("bound_phone", ""),
            "phone_app_collision": xk == PHONE_APP_XK,
            "synthetic": is_synth,
            "deletable": True,
            "_xk_full": xk,
        })
    _attach_quota(out)
    return out


XK_QUOTA_WINDOW = 24 * 3600
XK_QUOTA_ESTIMATE = 5


def _quota_now():
    return time.time()


def load_quota():
    if not os.path.exists(QUOTA_FILE):
        return {}
    try:
        with open(QUOTA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_quota(data):
    try:
        _write_private_json(QUOTA_FILE, data)
    except Exception:
        pass
    return data


def record_quota_use(xk, phone):
    with POOL_LOCK:
        return _record_quota_use(xk, phone)


def _record_quota_use(xk, phone):
    xk = str(xk or "")
    phone = str(phone or "")
    if not xk:
        return
    data = load_quota()
    rec = data.get(xk) or {}
    phones = rec.get("phones") or {}
    phones[phone] = _quota_now()
    rec["phones"] = phones
    rec["last_used"] = _quota_now()
    data[xk] = rec
    save_quota(data)


def mark_quota_blocked(xk, phone=None):
    with POOL_LOCK:
        return _mark_quota_blocked(xk, phone)


def _mark_quota_blocked(xk, phone=None):
    xk = str(xk or "")
    if not xk:
        return
    data = load_quota()
    rec = data.get(xk) or {}
    phones = rec.get("phones") or {}
    if phone:
        phones[str(phone)] = _quota_now()
    rec["phones"] = phones
    rec["blocked"] = True
    rec["blocked_at"] = _quota_now()
    data[xk] = rec
    save_quota(data)


def quota_status(xk):
    xk = str(xk or "")
    rec = load_quota().get(xk) or {}
    now = _quota_now()
    phones = {p: t for p, t in (rec.get("phones") or {}).items()
              if now - float(t) < XK_QUOTA_WINDOW}
    blocked = bool(rec.get("blocked"))
    if rec.get("blocked_at"):
        if now - float(rec["blocked_at"]) >= XK_QUOTA_WINDOW:
            blocked = False
    used = len(phones)
    return {"used": used, "limit": XK_QUOTA_ESTIMATE,
            "blocked": blocked, "left": max(0, XK_QUOTA_ESTIMATE - used)}


def _attach_quota(items):
    for it in items:
        q = quota_status(it.get("_xk_full") or "")
        it["quota_used"] = q["used"]
        it["quota_limit"] = q["limit"]
        it["quota_blocked"] = q["blocked"]
    return items


def pick_identity_with_quota(prefer=None):
    cands = []
    for key in REGISTERED_IDENTITIES:
        ident = build_identity(key)
        cands.append((key, ident))
    for item in load_har_identities():
        cands.append((item.get("key") or ("har:" + str(item.get("xk"))[:10]), item))

    seen_xk = set()
    uniq = []
    for key, ident in cands:
        xk = str(ident.get("xk") or "")
        if not xk or xk in seen_xk:
            continue
        seen_xk.add(xk)
        q = quota_status(xk)
        uniq.append((key, ident, q))

    if prefer:
        for key, ident, q in uniq:
            if str(ident.get("xk") or "") == str(prefer):
                return ident

    uniq.sort(key=lambda t: (t[2]["blocked"], t[2]["used"]))
    key, ident, q = uniq[0]
    return ident


def load_identity(create=True):
    if os.path.exists(DEVICE_FILE):
        try:
            with open(DEVICE_FILE, "r", encoding="utf-8") as f:
                ident = json.load(f)
            if ident.get("xk") and ident.get("devToken") is not None:
                ident.setdefault("pageUrl",
                                 builtin.BODIES["send_code"]["reqBody"]["pageUrl"])
                ident.setdefault("pool_key", DEFAULT_IDENTITY)
                ident.setdefault("with_devtoken", True)
                if _usable(ident):
                    return ident

        except Exception:
            pass
    if not create:
        return None
    ident = _default_identity()
    save_identity(ident)
    return ident


def _default_identity():
    items = load_har_identities()
    if items:
        return items[0]
    return build_identity(DEFAULT_IDENTITY)


def _usable(ident):
    if not ident:
        return False
    if not _valid_xc(ident.get("xc")):
        return False
    xk = str(ident.get("xk") or "")
    if not re.match(r"^[0-9a-f]{%d}$" % XK_LEN, xk.lower()):
        return False
    if _retired_xk(xk):
        return False
    known = {spec["xk"] for spec in REGISTERED_IDENTITIES.values()}
    if xk in known:
        return True
    return xk in {str(i.get("xk") or "") for i in load_har_identities()}

def save_identity(ident):
    ident = dict(ident)
    ident["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _write_private_json(DEVICE_FILE, ident)
    return ident


def reset_identity(kind="iphone"):
    keys = list(REGISTERED_IDENTITIES.keys())
    if kind == "har":
        items = [i for i in load_har_identities() if i.get("origin") != "synthetic"]
        if not items:
            raise ValueError("还没有导入过任何 HAR 身份，请先上传抓包 HAR")
        return save_identity(items[0])

    if kind == "synth":
        return save_identity(mint_synthetic_identity())

    if kind.startswith("synth:") or kind.startswith("har:"):
        want_synth = kind.startswith("synth:")
        items = load_har_identities()
        for item in items:
            if _identity_key_of(item) == kind:
                return save_identity(item)
        prefix = kind.split(":", 1)[1].split(":", 1)[0]
        for item in items:
            if str(item.get("xk") or "").startswith(prefix) and \
                    (bool(item.get("origin") == "synthetic") == want_synth):
                return save_identity(item)
        raise ValueError("找不到身份 %r（可能已被移除）" % kind)

    if kind == "rotate":
        avail = list_identities()
        cur_ident = load_identity() or {}
        cur_xk = str(cur_ident.get("xk") or "")

        by_xk = {}
        for a in avail:
            xk = str(a.get("_xk_full") or "")
            if not xk or xk in by_xk:
                continue
            by_xk[xk] = a
        if not by_xk:
            raise ValueError("没有可轮换的身份")

        xks = list(by_xk.keys())
        xks.sort(key=lambda x: (quota_status(x)["blocked"],
                                quota_status(x)["used"]))
        try:
            cur_idx = xks.index(cur_xk)
        except ValueError:
            cur_idx = -1
        target_xk = xks[(cur_idx + 1) % len(xks)]
        if len(xks) > 1 and target_xk == cur_xk:
            target_xk = xks[0]

        key = by_xk[target_xk]["key"]
        if key.startswith("synth:"):
            for item in load_har_identities():
                if str(item.get("xk") or "") == target_xk \
                        and item.get("origin") == "synthetic":
                    return save_identity(item)
        if key.startswith("har:"):
            for item in load_har_identities():
                if str(item.get("xk") or "") == target_xk:
                    return save_identity(item)
        if key in REGISTERED_IDENTITIES:
            return save_identity(build_identity(key))
        raise ValueError("轮换失败：找不到 xk=%s… 对应的身份" % target_xk[:10])

    if kind not in REGISTERED_IDENTITIES:
        raise ValueError("未知身份类型：%r（可选：%s 或 har 或 synth 或 rotate）"
                         % (kind, " / ".join(keys)))
    ident = build_identity(kind)
    return save_identity(ident)


def _identity_obj(key):
    key = str(key or "")
    if not key:
        return None
    if key in REGISTERED_IDENTITIES:
        return build_identity(key)
    for item in load_har_identities():
        if _identity_key_of(item) == key:
            return item
    return None


def delete_identity(key, clear_quota=False):
    key = str(key or "").strip()
    if not key:
        raise ValueError("缺少身份 key")
    if key in REGISTERED_IDENTITIES:
        raise ValueError("内置身份「%s」不可删除，只能切换"
                         % REGISTERED_IDENTITIES[key]["label"])

    target = None
    for item in list_identities():
        if item.get("key") == key:
            target = item
            break
    if target is None:
        raise ValueError("找不到身份 %r（可能已被删除）" % key)

    target_obj = _identity_obj(key) or {}
    xk = str(target.get("_xk_full") or target_obj.get("xk") or "")
    is_har = target.get("source") == "har"

    cur = load_identity(create=False) or {}

    removed = 0
    if os.path.exists(IDENTITY_FILE):
        try:
            with open(IDENTITY_FILE, "r", encoding="utf-8") as f:
                items = json.load(f)
        except Exception:
            items = []
        if isinstance(items, list):
            kept = []
            for it in items:
                if not isinstance(it, dict) or not it.get("xk"):
                    kept.append(it)
                    continue
                if _identity_key_of(it) == key:
                    removed += 1
                    continue
                kept.append(it)
            if removed:
                save_har_identities(kept)

    tomb = load_tombstones()
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    keys = {key}
    if is_har and xk:
        keys.add("har:" + xk[:10])
    for k in keys:
        tomb[k] = {"deleted_at": stamp, "label": target.get("label") or "",
                   "xk": xk, "source": target.get("source") or ""}
    save_tombstones(tomb)

    quota_cleared = False
    if clear_quota and xk:
        q = load_quota()
        if xk in q:
            q.pop(xk, None)
            save_quota(q)
            quota_cleared = True

    cur_xk = str(cur.get("xk") or "")
    cur_key = _identity_key_of(cur)
    cur_fp = (str(cur.get("imei") or ""), str(cur.get("cid") or ""))
    tgt_fp = (str(target_obj.get("imei") or ""), str(target_obj.get("cid") or ""))
    same_device = (cur_key == key
                   or (cur_xk == xk and bool(tgt_fp[0] or tgt_fp[1])
                       and cur_fp == tgt_fp))
    switched = None
    if same_device:
        try:
            switched = save_identity(pick_identity_with_quota())
        except Exception:
            switched = save_identity(build_identity(DEFAULT_IDENTITY))

    return {"ok": True, "deleted": key, "label": target.get("label"),
            "xk": xk, "removed_from_pool": removed,
            "tombstoned": sorted(keys), "quota_cleared": quota_cleared,
            "switched_to": (switched or {}).get("label"),
            "pool": list_identities()}


def mint_synthetic_identity(base_key=None, activate=True):
    if not base_key:
        cur = load_identity() or {}
        base_key = cur.get("pool_key") or DEFAULT_IDENTITY

    if base_key == "synth":
        cur = load_identity() or {}
        if cur.get("xk"):
            base = cur
        else:
            base = build_identity(DEFAULT_IDENTITY)
    elif base_key in REGISTERED_IDENTITIES:
        base = build_identity(base_key)
    elif str(base_key).startswith(("har:", "synth:")):
        prefix = str(base_key).split(":", 1)[1]
        match = [i for i in load_har_identities()
                 if str(i.get("xk") or "").startswith(prefix)]
        if not match:
            raise ValueError("找不到基线身份 %r" % base_key)
        base = match[0]
    else:
        raise ValueError("未知的基线身份：%r" % base_key)

    xk = str(base.get("xk") or "")
    ak = str(base.get("ak") or "")
    cv = str(base.get("cv") or "")
    if not xk:
        raise ValueError("基线身份缺少 xk")

    xc, sb, sn, sp, sv, nt = secrets.choice(KNOWN_DEVICE_PROFILES)

    ident = {
        "xk": xk,
        "imei": "oaid:" + secrets.token_hex(8),
        "sb": sb,
        "sn": sn,
        "sp": sp,
        "sv": sv,
        "cv": cv,
        "nt": nt,
        "xc": xc,
        "ak": ak,
        "cid": base64.b64encode(secrets.token_bytes(64)).decode(),
        "ctid": base64.b64encode(secrets.token_bytes(64)).decode(),
        "devToken": "",
        "with_devtoken": False,
        "pageUrl": base.get("pageUrl") or "CT00033",
        "origin": "synthetic",
        "pool_key": "synth",
        "label": "自造设备 · %s %s · %s" % (sb, sn, xc),
        "key": "synth:" + xk[:10] + ":" + secrets.token_hex(2),
        "imported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "synthetic": True,
        "base_xk": xk,
    }

    items = load_har_identities()
    items = [i for i in items if i.get("key") != ident["key"]]
    items.insert(0, ident)
    save_har_identities(items)

    if activate:
        save_identity(ident)
    return ident


def import_identity_from_har(har_text, activate=True, label=None, probe=False):
    try:
        from . import cmcc_har_identity as hi
    except Exception as ex:
        return {"ok": False, "error": "HAR 解析模块未加载：%s" % ex}

    try:
        picked = hi.pick_identity(har_text)
    except hi.HarIdentityError as ex:
        return {"ok": False, "error": str(ex)}
    except Exception as ex:
        return {"ok": False, "error": "HAR 解析异常：%r" % ex}

    ident = hi.to_identity(picked, label or (
        "HAR 导入设备 · %s %s" % (picked.get("sb") or "?", picked.get("sn") or "?")))

    warnings = []
    if ident.get("xc") and _known_bad_xc(ident.get("xc")):
        warnings.append("xc=%s 在实测中会被网关直接掐断连接（RST），"
                        "该 HAR 可能抓的不是完整的 uam 请求。" % ident["xc"])
    if ident.get("xk") == PHONE_APP_XK:
        warnings.append("这是**手机 App 正在使用**的设备身份。服务端复用它等于"
                        "「两个 App 端」变成了同一个设备：既可能互相顶号，"
                        "也更容易被网关判定为环境异常而返回 310000。"
                        "若只想在服务端独立登录，请抓一台**其它设备**（或模拟器）的包。")
    if not ident.get("devToken"):
        warnings.append("HAR 里没有 devToken（该端点的请求体本来就不带），"
                        "将以「不带 devToken」方式请求 —— 实测这样反而能过设备校验。")

    probe = probe_identity(ident) if probe else {"verdict": "not_probed", "detail": "导入不自动联网探测，可在面板手动探测"}
    if probe.get("verdict") == "xk_not_registered":
        return {"ok": False, "identity": describe(ident),
                "probe": probe, "warnings": warnings,
                "error": "这份 HAR 里的 xk 在服务端**未登记**（网关返回 403）。"
                         "请抓包时确认是真实 App 的登录请求，而不是别的客户端。"}


    items = load_har_identities()
    key = "har:" + str(ident["xk"])[:10]
    ident["key"] = key
    ident["imported_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    items = [i for i in items if str(i.get("xk")) != str(ident["xk"])]
    items.insert(0, ident)
    save_har_identities(items)

    note = "已从 HAR 导入设备身份：%s %s（xk %s…）" % (
        ident.get("sb") or "?", ident.get("sn") or "?", ident["xk"][:10])
    if activate:
        save_identity(ident)
        note += "，并已切换为当前使用的身份。"

    return {"ok": True, "identity": describe(ident), "probe": probe,
            "warnings": warnings, "note": note,
            "pool": list_identities()}


def probe_identity(ident, phone="10000000000"):
    out = {"verdict": "unknown", "detail": ""}
    if not ident or not ident.get("xk"):
        out["detail"] = "身份缺少 xk"
        return out

    body = json.loads(json.dumps(builtin.BODIES["three_net"]))
    try:
        body = _apply(body, ident)
    except ValueError as ex:
        out["verdict"] = "invalid"
        out["detail"] = str(ex)
        return out
    cell, _ = cmcc_crypto.cell_num(phone)
    body["reqBody"]["cellNum"] = cell
    body["reqBody"]["verifyCode"] = "000000"
    body["tel"] = phone
    r = _post(builtin.URLS["three_net"], body, ident["xk"])
    st = r.get("status")
    txt = str(r.get("text") or "")
    obj = _decrypt(r.get("content") or b"")
    out["http_status"] = st
    out["retCode"] = obj.get("retCode")
    out["retDesc"] = obj.get("retDesc")
    if st == 403:
        out["verdict"] = "xk_not_registered"
        out["detail"] = "网关 403 —— 该 xk 未在服务端登记"
    elif st == 200:
        out["verdict"] = "xk_registered"
        out["detail"] = ("网关放行 —— 该 xk 已登记（探测号码无档案，"
                         "返回 %s 属正常）" % (obj.get("retCode") or "业务码"))
    elif st == 0 and ("reset" in txt.lower() or "closed abruptly" in txt.lower()):
        out["verdict"] = "xc_rejected"
        out["detail"] = "连接被网关掐断 —— xc=%s 不被接受" % ident.get("xc")
    else:
        out["verdict"] = "unknown"
        out["detail"] = "HTTP %s %s" % (st, txt[:120])
    return out


def describe(ident):
    if not ident:
        return {}
    xk = str(ident.get("xk") or "")
    dt = str(ident.get("devToken") or "")
    return {
        "model": "%s %s" % (ident.get("sb") or "?", ident.get("sn") or "?"),
        "imei": ident.get("imei", ""),
        "xk_mask": (xk[:10] + "…" + xk[-6:]) if len(xk) > 20 else xk,
        "devtoken_mask": (dt[:6] + "…" + dt[-4:]) if len(dt) > 12 else (
            "(不使用)" if not dt else dt),
        "origin": ident.get("origin", ""),
        "label": ident.get("label", ""),
        "pool_key": (ident.get("key") or ident.get("pool_key") or DEFAULT_IDENTITY),
        "with_devtoken": bool(ident.get("with_devtoken", True)),
        "xc": ident.get("xc", ""),
        "ak": (str(ident.get("ak") or "")[:8] + "…") if ident.get("ak") else "",
        "phone_app_collision": str(ident.get("xk") or "") == PHONE_APP_XK,
        "deletable": _identity_key_of(ident) not in REGISTERED_IDENTITIES,
        "quota": quota_status(xk),
        "updated_at": ident.get("updated_at", ""),
        "imported_at": ident.get("imported_at", ""),
        "file": os.path.basename(DEVICE_FILE),
    }


def _apply(body, ident):
    for k in TOP_FIELDS:
        body[k] = ident.get(k, "")
    if ident.get("ak"):
        body["ak"] = ident["ak"]
    if not _valid_xc(body.get("xc")):
        raise ValueError(
            "xc=%r 格式不合法（应为 A2xxx / B2xxx 之类），已阻止发送。"
            % body.get("xc"))
    rb = body["reqBody"]
    if ident.get("with_devtoken", True) and ident.get("devToken"):
        rb["devToken"] = ident["devToken"]
    else:
        rb.pop("devToken", None)
    rb["imei"] = ident.get("imei", "")
    rb["pageUrl"] = ident.get("pageUrl") or "CT00033"
    rb["sendSmsFlag"] = "0"
    return body


def _post(url, body, xk):
    headers, payload, _ = cmcc_crypto.build_signed(url, body, xk)
    h = {k: v for k, v in headers.items()
         if k.lower() not in ("host", "connection", "content-length", "accept-encoding")}
    h.setdefault("User-Agent", UA_APP)
    if cf_requests is None:
        return {"status": 0, "text": "curl_cffi 未安装，无法发起实网请求",
                "headers": {}, "content": b""}
    s = None
    try:
        s = http_pool.acquire(http_pool.IMPERSONATE_SMS)
        if s is None:
            s = cf_requests.Session(impersonate=http_pool.IMPERSONATE_SMS, trust_env=False)
        try:
            s.cookies.clear()
        except Exception:
            pass
        r = s.post(url, data=payload.encode() if isinstance(payload, str) else payload,
                   headers=h, impersonate=http_pool.IMPERSONATE_SMS, timeout=25)
        return {"status": r.status_code, "text": r.text,
                "headers": {k.lower(): v for k, v in r.headers.items()},
                "content": r.content}
    except Exception as e:
        return {"status": 0, "text": "%s: %s" % (type(e).__name__, e),
                "headers": {}, "content": b""}
    finally:
        if s is not None:
            http_pool.release(s)


def _decrypt(content):
    try:
        return json.loads(cmcc_crypto.decrypt_body(content).decode("utf-8"))
    except Exception:
        return {}


def _session_from_setcookie(sc):
    m = re.search(r"JSESSIONID=([^;,]+)", sc or "")
    if not m:
        return ""
    uid = (re.search(r"(?:^|[;,]\s*)UID=([^;,]+)", sc or "") or [None, ""])[1]
    tid = (re.search(r"ticketID=([^;,]+)", sc or "") or [None, "POD9"])[1]
    return ("JSESSIONID=%s; UID=%s; Comment=SessionServer-unity; "
            "Path=/;HTTPOnly; ticketID=%s; Secure" % (m.group(1), uid, tid))


def _send_code_once(phone, ident):
    body = json.loads(json.dumps(builtin.BODIES["send_code"]))
    for k in TOP_FIELDS:
        if k in body:
            body[k] = ident.get(k, "")
    if ident.get("ak"):
        body["ak"] = ident["ak"]
    if not _valid_xc(body.get("xc")):
        return ({"ok": False, "error": "xc=%r 格式不合法，已阻止发送"
                 % body.get("xc"), "device": describe(ident)}, {})
    rb = body["reqBody"]
    for k in ("imei", "pageUrl"):
        if k in rb:
            rb[k] = ident.get(k, "")

    rb["cellNum"] = phone
    url = builtin.URLS["send_code"]
    r = _post(url, body, ident["xk"])
    obj = _decrypt(r.get("content") or b"")
    ok = bool(obj) and obj.get("retCode") == "000000"
    out = {"ok": ok, "status": r.get("status"), "retCode": obj.get("retCode"),
           "retDesc": obj.get("retDesc"), "phone": phone, "rsp": obj,
           "device": describe(ident)}
    if ok:
        out["note"] = ("验证码已下发到 %s（用服务端端自己的设备身份发的，"
                       "请用同一身份登录）" % phone)
    else:
        out["note"] = "发码失败：%s" % (obj.get("retDesc")
                                       or (r.get("text") or "")[:200])
        if obj.get("retCode") == "223027":
            out["note"] += ("（该 xk 的 24 小时短信登录号码配额已用尽 —— "
                            "配额按设备 xk 计算，换设备指纹无效；"
                            "需要导入另一台真机的抓包 HAR 才能拿到新的 xk）")
        elif r.get("status") == 403:
            out["note"] += "（HTTP 403 —— 该 xk 未在服务端登记，或 ak/cv 不配套）"
        elif ("Connection reset" in str(r.get("text") or "")
              or "closed abruptly" in str(r.get("text") or "")):
            out["note"] += ("（连接被网关掐断 —— 该 xc 不被接受，"
                            "请重新抓包导入完整身份）")
    return (out, obj)


def send_code(phone, ident=None, auto_switch=True):
    phone = (phone or "").strip()
    if not re.match(r"^1\d{10}$", phone):
        return {"ok": False, "error": "手机号格式不正确（需 11 位，1 开头）"}
    ident = ident or load_identity()
    out, obj = _send_code_once(phone, ident)

    if out.get("ok"):
        record_quota_use(ident.get("xk"), phone)
        out["_ident"] = ident  # 实际发码身份快照，登录必须沿用（防竞态猜身份）
        return out

    if (auto_switch and str(obj.get("retCode") or "") == "223027"):
        mark_quota_blocked(ident.get("xk"), phone)
        with POOL_LOCK:
            alt = pick_identity_with_quota()
        alt_xk = str(alt.get("xk") or "")
        cur_xk = str(ident.get("xk") or "")
        if alt_xk and alt_xk != cur_xk:
            out2, obj2 = _send_code_once(phone, alt)
            if out2.get("ok"):
                record_quota_use(alt_xk, phone)
                out2["auto_switched"] = True
                out2["from_device"] = describe(ident)
                out2["note"] += ("（已自动从配额用尽的 xk %s… 切换到 %s…，"
                                 "登录时会自动沿用该身份）"
                                 % (cur_xk[:10], alt_xk[:10]))
                out2["_ident"] = alt
                try:
                    with POOL_LOCK:
                        save_identity(alt)
                    out2["device"] = describe(alt)
                except Exception:
                    pass
                return out2
            out["auto_switched"] = True
            out["note"] += ("　自动切换到另一 xk 后仍失败：%s"
                            % (out2.get("note") or ""))
            out["retCode"] = out2.get("retCode") or out.get("retCode")
            out["retDesc"] = out2.get("retDesc") or out.get("retDesc")
            return out
        out["note"] += ("　当前没有其它可用的 xk —— 请导入另一台真机的抓包 HAR，"
                        "每台真机对应一个独立的 24h 号码配额")
    return out


def _post_with_retry(url, body, xk, tries=3, delays=(0, 4, 9)):
    last = None
    obj = {}
    for i in range(max(1, tries)):
        wait = delays[i] if i < len(delays) else 0
        if wait:
            time.sleep(wait)
        last = _post(url, body, xk)
        obj = _decrypt(last.get("content") or b"")
        if str(obj.get("retCode") or "") != "310000":
            break
    return last, obj


def _login_state_fallback(phone, code, ident):
    body = json.loads(json.dumps(builtin.BODIES["login"]))
    try:
        body = _apply(body, ident)
    except ValueError:
        return None, {}
    cell, _ = cmcc_crypto.cell_num(phone)
    rb = body["reqBody"]
    tn_rb = builtin.BODIES["three_net"]["reqBody"] or {}
    for k in ("channelId", "imei", "pageUrl", "sendSmsFlag"):
        if k in tn_rb:
            rb[k] = tn_rb[k]
    rb["cellNum"] = cell
    rb["verifyCode"] = code
    body["tel"] = phone
    r = _post(builtin.URLS["login"], body, ident["xk"])
    return r, _decrypt(r.get("content") or b"")


def login(phone, code, ident=None):
    phone = (phone or "").strip()
    code = (code or "").strip()
    if not re.match(r"^1\d{10}$", phone):
        return {"ok": False, "error": "手机号格式不正确（需 11 位，1 开头）"}
    if not code:
        return {"ok": False, "error": "请填写短信验证码"}
    ident = ident or load_identity()
    body = json.loads(json.dumps(builtin.BODIES["three_net"]))
    try:
        body = _apply(body, ident)
    except ValueError as e:
        return {"ok": False, "error": str(e), "device": describe(ident)}
    cell, _ = cmcc_crypto.cell_num(phone)
    body["reqBody"]["cellNum"] = cell
    body["reqBody"]["verifyCode"] = code
    body["tel"] = phone
    url = builtin.URLS["three_net"]
    r, obj = _post_with_retry(url, body, ident["xk"])
    sc = (r.get("headers") or {}).get("set-cookie", "")
    app_token = _session_from_setcookie(sc)
    ok = bool(app_token)
    attempts = [{"path": "#233 uamthreenetworklogin (server device)",
                 "status": r.get("status"), "retCode": obj.get("retCode"),
                 "retDesc": obj.get("retDesc"), "session": app_token}]
    used_fallback = False

    if not ok and str(obj.get("retCode") or "") == "310000":
        r2, obj2 = _login_state_fallback(phone, code, ident)
        if obj2:
            used_fallback = True
            sc2 = (r2.get("headers") or {}).get("set-cookie", "")
            tok2 = _session_from_setcookie(sc2)
            attempts.append({"path": "#236 uamstatelogin (fallback)",
                             "status": r2.get("status"),
                             "retCode": obj2.get("retCode"),
                             "retDesc": obj2.get("retDesc"), "session": tok2})
            if tok2:
                r, obj, app_token, ok = r2, obj2, tok2, True

    out = {"ok": ok, "status": r.get("status"), "retCode": obj.get("retCode"),
           "retDesc": obj.get("retDesc"), "phone": phone,
           "rsp_body": obj.get("rspBody"),
           "app_token": app_token, "device": describe(ident),
           "attempts": attempts, "fallback_used": used_fallback,
           "note": ("服务端端已取得自己的会话，未调用 autoLogin，"
                    "手机 App 登录态不受影响") if ok else None}
    if not ok:
        out["note"] = "登录失败：%s" % (obj.get("retDesc") or (r.get("text") or "")[:200])
        rc = str(obj.get("retCode") or "")
        if rc == "310000":
            out["note"] += ("（310000 是服务端的**前置风控拒绝** —— 网关在验证码校验"
                            "之前就把请求挡下了，并非验证码错误，也与报文构造无关："
                            "实测同一份报文（含真机原样抓包）会在 310000 与 223028 "
                            "之间随机跳变，触发条件是请求频率。"
                            "处置：① 静置 1~2 分钟再试；② 不要连点「发送验证码/登录」；"
                            "③ 点「轮换身份」换一套设备身份；"
                            "④ 若刚导入的 HAR 就是手机 App 自身那台设备，"
                            "请改用另一台设备的抓包）")
        elif rc == "223028":
            out["note"] += ("（验证码与发码设备身份不匹配 —— "
                            "请确保发码和登录用的是同一套设备身份）")
        elif rc == "214100":
            out["note"] += ("（触发运营商风控 —— 实测多为「验证码已被使用过」，"
                            "同一验证码重复提交即返回此码；请重新下发一条新验证码）")
        elif rc == "223027":
            out["note"] += ("（该 xk 的 24 小时短信登录号码配额已用尽 —— "
                            "配额按 xk 计算，换设备指纹无效，"
                            "需要导入另一台真机的抓包 HAR 才能获得新的 xk）")
        elif rc == "220210":
            out["note"] += ("（已越过前置校验，但该号码在 uamstatelogin 上被业务层拒绝："
                            "『当前用户非停机用户』—— 属账号状态问题，不是构造问题）")
        elif r.get("status") == 403:
            out["note"] += ("（HTTP 403 —— 该 xk 未在服务端登记，"
                            "或 ak 与 xc 家族不配套；请重新导入 HAR 身份）")
        elif r.get("status") == 0 and ("reset" in str(r.get("text") or "").lower()):
            out["note"] += "（连接被网关掐断 —— 该 xc 不被接受，请重新抓包导入）"
    return out


def main():
    import argparse
    ap = argparse.ArgumentParser(description="服务端端独立 App 端（B 方案）")
    ap.add_argument("cmd", choices=["send", "login", "device", "pool", "reset",
                                    "import", "probe"])
    ap.add_argument("--phone", default="")
    ap.add_argument("--code", default="")
    ap.add_argument("--har", default="", help="import 用的 HAR 文件路径")
    ap.add_argument("--kind", default="rotate",
                    choices=["iphone", "har", "rotate", "synth"],
                    help="reset 用的身份类型：iphone=内置 iOS 设备，"
                         "har=最近导入的 HAR 身份，synth=自造新设备，"
                         "rotate=轮换到下一个")
    args = ap.parse_args()

    if args.cmd == "device":
        ident = load_identity()
        print("服务端端设备身份：")
        for k, v in describe(ident).items():
            print("  %-14s %s" % (k, v))
        print("  文件          %s" % DEVICE_FILE)
        return 0
    if args.cmd == "pool":
        print("可用身份（内置池 + HAR 导入）：")
        cur = (load_identity() or {}).get("pool_key", DEFAULT_IDENTITY)
        for item in list_identities():
            mark = " ← 当前" if item["key"] == cur else ""
            print("  [%s] %s" % (item["key"], item["label"]))
            print("        xk=%s  xc=%s  devToken=%s%s"
                  % (item["xk_mask"], item["xc"],
                     "带" if item["with_devtoken"] else "不带", mark))
        return 0
    if args.cmd == "import":
        if not args.har or not os.path.isfile(args.har):
            print("请用 --har <HAR文件路径> 指定抓包文件")
            return 1
        with open(args.har, "r", encoding="utf-8", errors="replace") as f:
            har_text = f.read()
        r = import_identity_from_har(har_text)
        if not r.get("ok"):
            print("✗ 导入失败：%s" % (r.get("error") or "未知错误"))
            for w in r.get("warnings") or []:
                print("  ⚠ %s" % w)
            return 1
        print("✔ %s" % (r.get("note") or "导入完成"))
        print("  探测：%s" % ((r.get("probe") or {}).get("detail") or ""))
        for w in r.get("warnings") or []:
            print("  ⚠ %s" % w)
        return 0
    if args.cmd == "probe":
        r = probe_identity(load_identity())
        print("探测当前身份：%s" % (r.get("detail") or ""))
        print("  HTTP %s  retCode=%s" % (r.get("http_status"), r.get("retCode")))
        return 0 if r.get("verdict") == "xk_registered" else 1
    if args.cmd == "reset":
        try:
            ident = reset_identity(args.kind)
        except ValueError as ex:
            print("✗ %s" % ex)
            return 1
        print("已重置服务端端设备身份（%s）：" % args.kind)
        for k, v in describe(ident).items():
            print("  %-14s %s" % (k, v))
        return 0
    if not re.match(r"^1\d{10}$", args.phone or ""):
        print("手机号格式不对")
        return 1
    if args.cmd == "send":
        r = send_code(args.phone)
        print("发码 → %s  HTTP %s  retCode=%s  %s"
              % (args.phone, r.get("status"), r.get("retCode"), r.get("retDesc")))
        print("  %s" % (r.get("note") or ""))
        return 0 if r.get("ok") else 1
    r = login(args.phone, args.code)
    print("三网登录 → %s  HTTP %s  retCode=%s  %s"
          % (args.phone, r.get("status"), r.get("retCode"), r.get("retDesc")))
    if r.get("ok"):
        print("  ✔ 服务端端自己的会话：%s" % (r.get("app_token") or "")[:60])
        print("  %s" % (r.get("note") or ""))
        return 0
    print("  ✗ %s" % (r.get("note") or ""))
    return 1


if __name__ == "__main__":
    sys.exit(main())

