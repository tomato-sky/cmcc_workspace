import json
import urllib.parse


TOP_KEYS = ("xk", "imei", "sb", "sn", "sp", "sv", "cv", "nt", "xc", "ak",
            "cid", "ctid", "prov", "city")


class HarIdentityError(Exception):
    pass


def _decrypt_body(enc_b64):
    from .cmcc_crypto import decrypt_request_body
    try:
        return json.loads(decrypt_request_body(enc_b64))
    except Exception as ex:
        raise HarIdentityError("请求体解密失败（%s）—— 请确认是 App 登录瞬间的抓包" % ex)


def extract_identities(har_text):
    har_text = (har_text or "").lstrip("\ufeff").strip()
    if not har_text:
        raise HarIdentityError("HAR 内容为空，请重新选择文件")
    try:
        har = json.loads(har_text)
    except Exception as ex:
        raise HarIdentityError("HAR 解析失败（文件可能不完整）：%r" % ex)

    entries = ((har.get("log") or {}).get("entries") or []) if isinstance(har, dict) else []
    if not entries:
        raise HarIdentityError("HAR 里没有找到任何请求记录")

    found = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        req = e.get("request") or {}
        url = req.get("url", "") or ""
        path = urllib.parse.urlsplit(url).path
        if "/uam" not in path.lower():
            continue
        pd = req.get("postData") or {}
        text = pd.get("text") or ""
        if not text:
            continue
        try:
            obj = _decrypt_body(text)
        except HarIdentityError:
            continue
        if not obj.get("xk"):
            continue

        ident = {}
        for k in TOP_KEYS:
            if obj.get(k) not in (None, ""):
                ident[k] = obj[k]

        rb = obj.get("reqBody") or {}

        if rb.get("devToken"):
            ident["devToken"] = rb["devToken"]
        ident["pageUrl"] = rb.get("pageUrl") or ident.get("pageUrl") or "CT00033"

        tel = str(obj.get("tel") or "")
        ident["_tel"] = "" if tel == "99999999999" else tel
        ident["_path"] = path
        ident["_time"] = e.get("startedDateTime", "") or ""
        ident["_has_devtoken"] = bool(ident.get("devToken"))
        found.append(ident)

    if not found:
        raise HarIdentityError(
            "HAR 里没有找到可用的 uam 登录请求（需要 App 登录瞬间抓到的 "
            "/uam*login 请求，且它的加密请求体要完整）")

    found.sort(key=lambda x: x.get("_time", ""), reverse=True)
    return found


def pick_identity(har_text):
    cands = extract_identities(har_text)
    for c in cands:
        if c.get("_has_devtoken"):
            return c
    for c in cands:
        if c.get("_tel"):
            return c
    return cands[0]


def to_identity(ident, label="HAR 导入设备"):
    out = {
        "xk": ident["xk"],
        "imei": ident.get("imei", ""),
        "sb": ident.get("sb", ""),
        "sn": ident.get("sn", ""),
        "sp": ident.get("sp", ""),
        "sv": ident.get("sv", ""),
        "cv": ident.get("cv", ""),
        "nt": ident.get("nt", ""),
        "xc": ident.get("xc", ""),
        "ak": ident.get("ak", ""),
        "cid": ident.get("cid", ""),
        "ctid": ident.get("ctid", ""),
        "devToken": ident.get("devToken", ""),
        "pageUrl": ident.get("pageUrl", "CT00033"),
        "origin": "har-import",
        "pool_key": "har",
        "with_devtoken": bool(ident.get("devToken")),
        "label": label,
    }


    return out

