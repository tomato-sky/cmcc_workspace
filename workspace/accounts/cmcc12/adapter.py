"""cmcc12 server-device 登录 → 工作站共享账号池适配层。

设计要点：
- Cmcc12LoginSession 与工作站 AppLoginSession 同接口（send_sms/login/
  sms_status/export_context/user_info/device_id/sms_sent_at/sms_request_id），
  账号路由可无差别消费，登录成功产出 cookie/profile/app_context 进
  UnifiedLogins.remember，之后所有功能走原共享账号逻辑。
- 不使用 cmcc_sms 的全局 STATE：直接调用 cmcc_app2.send_code/login 并显式
  传入本会话捕获的设备身份快照，发码与登录同身份；多账号并发时各会话
  身份互不串扰。身份池文件读写由 cmcc_app2.POOL_LOCK 串行化。
- cmcc12 的 app_token 本质是 JSESSIONID 会话串（JSESSIONID/UID/ticketID），
  与工作站 cookie 同格式，直接映射；灵犀 token 仍由工作站 exchange_cookie 换取。
- profile（provinceCode/cityCode）先从登录 rspBody 提取，缺失时用工作站
  AppLoginSession.refresh() 补齐（同时拿到 refreshToken/validityTerm 与
  工作站 xk）；补齐失败不丢弃已登录会话。
- 验证码只在内存中传递，不落库、不进日志；API 只回脱敏设备信息。
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import secrets
import time
from math import ceil
from pathlib import Path

from workspace.accounts.login import (
    AppCredentialError,
    AppLoginError,
    AppLoginSession,
    SMS_COOLDOWN_SECONDS,
    SMS_VALID_SECONDS,
)
from . import cmcc_app2
from .cmcc_sms import _login_hint

LOGIN_METHOD = 'cmcc12'
WORKSPACE_METHOD = 'workspace'

_configured_dir = None


def configure(data_dir) -> Path:
    """把 cmcc12 身份池状态指向工作站数据目录（DATA_DIR/cmcc12，700/600）。"""
    global _configured_dir
    _configured_dir = Path(cmcc_app2.configure_paths(str(data_dir)))
    return _configured_dir


def _ensure_configured():
    if _configured_dir is None:
        from runtime_paths import DATA_DIR
        configure(DATA_DIR)


def _mask(value, keep=6):
    value = str(value or '')
    return value[:keep] + '…' + value[-4:] if len(value) > keep + 4 else value


def _public_pool(items):
    """身份池对外视图：去掉 _xk_full 等全值字段。"""
    out = []
    for item in items or []:
        view = {k: v for k, v in item.items() if not k.startswith('_')}
        phone = str(view.get('bound_phone') or '')
        if len(phone) == 11:
            view['bound_phone'] = phone[:3] + '****' + phone[-4:]
        out.append(view)
    return out


def device_pool_status() -> dict:
    _ensure_configured()
    with cmcc_app2.POOL_LOCK:
        ident = cmcc_app2.load_identity()
        current = cmcc_app2.describe(ident)
        imei = str(current.get('imei') or '')
        if len(imei) > 8:
            current['imei'] = imei[:4] + '…' + imei[-4:]
        return {
            'current': current,
            'pool': _public_pool(cmcc_app2.list_identities()),
        }


def device_import_har(har_text, activate=True) -> dict:
    _ensure_configured()
    if not (har_text or '').strip():
        raise AppLoginError('没有收到 HAR 内容，请重新选择抓包文件。')
    with cmcc_app2.POOL_LOCK:
        result = cmcc_app2.import_identity_from_har(har_text, activate=activate)
    if not result.get('ok'):
        raise AppLoginError(str(result.get('error') or '导入 HAR 失败。'))
    return {'message': result.get('note') or 'HAR 身份已导入', **device_pool_status()}


def device_synth(base_key=None) -> dict:
    _ensure_configured()
    try:
        with cmcc_app2.POOL_LOCK:
            ident = cmcc_app2.mint_synthetic_identity(base_key=base_key or None, activate=True)
    except ValueError as exc:
        raise AppLoginError(str(exc)) from exc
    return {'message': f"已自造设备身份：{ident.get('label') or ''}（沿用已登记 xk）",
            **device_pool_status()}


def device_delete(key, clear_quota=False) -> dict:
    _ensure_configured()
    if not key:
        raise AppLoginError('请选择要删除的设备身份。')
    try:
        with cmcc_app2.POOL_LOCK:
            result = cmcc_app2.delete_identity(key, clear_quota=bool(clear_quota))
    except ValueError as exc:
        raise AppLoginError(str(exc)) from exc
    if result.get('ok') is False:
        raise AppLoginError(str(result.get('error') or '删除设备身份失败。'))
    return {'message': f"已删除设备：{result.get('label') or key}", **device_pool_status()}


def device_rotate(kind='rotate') -> dict:
    _ensure_configured()
    kind = kind if kind in ('rotate', 'iphone', 'har', 'synth') or str(kind).startswith(('har:', 'synth:')) else 'rotate'
    try:
        with cmcc_app2.POOL_LOCK:
            ident = cmcc_app2.reset_identity(kind)
    except ValueError as exc:
        raise AppLoginError(str(exc)) from exc
    return {'message': f"已切换设备身份：{ident.get('label') or kind}", **device_pool_status()}


def _profile_from_rsp(rsp_body) -> dict:
    profile = {}
    body = rsp_body
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            body = {}
    if isinstance(body, dict):
        for key in ('provinceCode', 'cityCode', 'carrierOperator'):
            if body.get(key):
                profile[key] = str(body[key])
        for key in ('refreshToken', 'validityTerm'):
            if body.get(key):
                profile['_' + key] = body[key]
    return profile


class Cmcc12LoginSession:
    """与 AppLoginSession 同接口的 cmcc12 登录会话（单手机号、单身份快照）。"""

    login_method = LOGIN_METHOD
    slider_required = False

    def __init__(self, *, transport=None, profile_resolver=None):
        _ensure_configured()
        self.device_id = secrets.token_hex(8)
        self.phone = ''
        self.cookie = ''
        self.user_info = {}
        self.sms_sent_at = 0
        self.sms_request_id = ''
        self.app_authenticated = False
        self.refresh_token = ''
        self.validity_term = ''
        self.refreshed_at = 0
        self.xk = 'null'  # 工作站 xk（init ssv），与 cmcc12 设备 xk 不同，勿混用
        self._ident = None          # 发码时捕获的设备身份快照（dict）
        self._ident_public = {}
        # transport/profile_resolver 仅供测试注入 mock，生产为 None 走真实 cmcc12
        self._transport = transport
        self._profile_resolver = profile_resolver

    # -- 与 AppLoginSession 对齐的只读属性 --
    @property
    def slider_challenge_id(self):
        return ''

    def slider_challenge(self):
        return None

    def sms_status(self, *, reused=False):
        age = time.monotonic() - self.sms_sent_at
        return {'sent': True,
                'phone_masked': self.phone[:3] + '****' + self.phone[-4:],
                'sms_request_id': self.sms_request_id, 'sms_reused': reused,
                'slider_required': False, 'challenge': None,
                'app_login_complete': self.app_authenticated,
                'retry_after': max(0, ceil(SMS_COOLDOWN_SECONDS - age)),
                'expires_in': max(0, ceil(SMS_VALID_SECONDS - age))}

    def export_context(self):
        ident = self._ident or {}
        return {
            'device_id': self.device_id,
            'xk': self.xk,
            'refreshToken': self.refresh_token,
            'validityTerm': self.validity_term,
            'refreshed_at': self.refreshed_at,
            'login_method': LOGIN_METHOD,
            # cmcc12 设备身份快照（随账号凭据加密存储）：autoLogin 续期与
            # 身份引用用；pool_key 指向身份池条目。
            'cmcc12': {
                'pool_key': ident.get('key') or ident.get('pool_key') or 'iphone',
                'label': ident.get('label') or '',
                'origin': ident.get('origin') or '',
                'identity': {k: ident.get(k, '') for k in (
                    *cmcc_app2.TOP_FIELDS, 'ak', 'devToken', 'pageUrl',
                    'with_devtoken', 'key', 'pool_key', 'label', 'origin')},
            },
        }

    # -- 发码 / 登录 --
    def _capture_identity(self):
        with cmcc_app2.POOL_LOCK:
            ident = cmcc_app2.load_identity()
        self._ident = copy.deepcopy(ident)
        self._ident_public = cmcc_app2.describe(self._ident)
        # device_id 与身份绑定（稳定派生），供工作站 envelope cid 使用
        seed = str(self._ident.get('imei') or self._ident.get('cid') or self._ident.get('xk') or '')
        if seed:
            self.device_id = hashlib.sha256(seed.encode()).hexdigest()[:16]

    def send_sms(self, phone: str):
        if not isinstance(phone, str) or not re.fullmatch(r'1[3-9][0-9]{9}', phone):
            raise AppLoginError('请输入正确的 11 位手机号。')
        retry_after = ceil(SMS_COOLDOWN_SECONDS - (time.monotonic() - self.sms_sent_at))
        if self.sms_sent_at and retry_after > 0 and phone == self.phone:
            raise AppLoginError('验证码发送间隔为 60 秒，请稍候。',
                                code='SMS_COOLDOWN', retry_after=retry_after)
        self._capture_identity()
        # 先记尝试时间：网络超时也可能已下发，绝不自动重发
        self.sms_sent_at = time.monotonic()
        self.phone = ''
        self.app_authenticated = False
        self.cookie = ''
        if self._transport is not None:
            result = self._transport('send_code', phone, copy.deepcopy(self._ident))
        else:
            result = cmcc_app2.send_code(phone, ident=copy.deepcopy(self._ident))
            # 采用 send_code 返回的实际发码身份快照（配额切换后亦然），
            # 不再重读全局当前身份，避免并发轮换/导入导致身份错位。
            used = result.pop('_ident', None)
            if used:
                self._ident = copy.deepcopy(used)
                self._ident_public = cmcc_app2.describe(self._ident)
        if not result.get('ok'):
            code = str(result.get('retCode') or '')
            hint = _login_hint(code)
            message = hint or str(result.get('error') or result.get('note') or '验证码发送失败，请稍后重试。')
            raise AppLoginError(message, code=code or 'SMS_SEND_FAILED')
        self.phone = phone
        self.sms_request_id = secrets.token_urlsafe(18)
        return self.sms_status()

    def login(self, phone: str, code: str, *, risk_token='', challenge_id='') -> str:
        if not self.phone or phone != self.phone:
            raise AppLoginError('请先向该手机号发送验证码。')
        if self.app_authenticated and self.cookie:
            return self.cookie
        if time.monotonic() - self.sms_sent_at >= SMS_VALID_SECONDS:
            self.phone = ''
            raise AppLoginError('验证码已超过 10 分钟，请重新获取。', code='SMS_EXPIRED')
        if not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}', code):
            raise AppLoginError('请输入 6 位短信验证码。')
        if self._transport is not None:
            result = self._transport('login', phone, code, copy.deepcopy(self._ident))
        else:
            result = cmcc_app2.login(phone, code, ident=copy.deepcopy(self._ident))
        cookie = str(result.get('app_token') or '')
        if not result.get('ok') or 'JSESSIONID=' not in cookie:
            attempts = result.get('attempts') or []
            code_value = str(result.get('retCode') or (attempts[-1].get('retCode') if attempts else '') or '')
            hint = _login_hint(code_value)
            message = hint or str(result.get('note') or result.get('error') or '登录失败，请核对验证码后重试。')
            raise AppLoginError(message, code=code_value or 'SMS_LOGIN_FAILED')
        self.cookie = cookie
        self.app_authenticated = True
        profile = _profile_from_rsp(result.get('rsp_body'))
        self.refresh_token = str(profile.pop('_refreshToken', '') or '')
        self.validity_term = profile.pop('_validityTerm', '') or ''
        self.user_info = profile
        self._complete_profile()
        self.refreshed_at = time.time()
        return self.cookie

    def _complete_profile(self):
        """profile 缺 province/city 时用工作站 refresh 补齐；失败保留会话。"""
        if self.user_info.get('provinceCode') and self.user_info.get('cityCode'):
            return
        try:
            if self._profile_resolver is not None:
                resolved = self._profile_resolver(self.phone, self.cookie) or {}
                self.cookie = resolved.get('cookie') or self.cookie
                self.user_info.update(resolved.get('profile') or {})
                self.refresh_token = resolved.get('refreshToken') or self.refresh_token
                self.validity_term = resolved.get('validityTerm') or self.validity_term
                self.xk = resolved.get('xk') or self.xk
                return
            flow = AppLoginSession(device_id=self.device_id, xk='null',
                                   cookie=self.cookie, phone=self.phone,
                                   app_authenticated=True,
                                   refresh_token=self.refresh_token,
                                   validity_term=self.validity_term)
            flow.refresh()
            self.cookie = flow.cookie or self.cookie
            self.user_info.update(flow.user_info)
            self.refresh_token = flow.refresh_token or self.refresh_token
            self.validity_term = flow.validity_term or self.validity_term
            self.xk = flow.xk
        except Exception:
            # 会话已取得，profile 补齐失败不丢弃登录；功能侧按缺失处理，
            # 后台维护 refresh 会再尝试补齐。
            pass


# 发码阶段不可回退的情形：输入错误与频控冷却，换通道重发只会加重频控。
_NO_FALLBACK_SEND_CODES = {'SMS_COOLDOWN', '214257'}  # 214257=服务端频控，换通道只会加重
# 登录阶段验证码本身错误：不提示重新获取之外的通道切换。
_CODE_ERROR_CODES = {'213010', '213007'}


class UnifiedLoginSession:
    """统一短信登录会话：对外只有一个入口，不区分内部通道。

    策略：
    - 发码先走服务端设备身份通道；失败（输入错误/冷却除外）时静默改用
      备用通道重新发码，并记住本会话实际发码的通道。验证码与发码通道/
      设备身份绑定，绝不拿一个通道的验证码去另一个通道登录。
    - 登录按实际发码通道提交。主通道登录明确失败且非验证码错误时，
      提示重新获取验证码，不自动重发短信（避免频控）；下一次发码会
      重新走上面的发码策略。
    - app_context 内部仍记录实际通道，供后台会话维护使用；对外
      sms_status / 账号 public 输出不暴露通道区分。
    """

    slider_required = False

    def __init__(self, *, primary=None, fallback_factory=None):
        self._primary = primary if primary is not None else Cmcc12LoginSession()
        self._fallback_factory = fallback_factory or (lambda: AppLoginSession())
        self._active = self._primary
        self._channel = LOGIN_METHOD
        self._last_attempt_at = 0.0
        self._last_attempt_phone = ''  # 内部标记，不对外暴露

    # -- 委托属性（与 AppLoginSession 同接口） --
    @property
    def phone(self):
        return self._active.phone

    @phone.setter
    def phone(self, value):
        self._active.phone = value

    @property
    def cookie(self):
        return self._active.cookie

    @property
    def user_info(self):
        return self._active.user_info

    @property
    def device_id(self):
        return self._active.device_id

    @device_id.setter
    def device_id(self, value):
        self._active.device_id = value

    @property
    def sms_sent_at(self):
        return self._active.sms_sent_at

    @property
    def sms_request_id(self):
        return self._active.sms_request_id

    @property
    def app_authenticated(self):
        return self._active.app_authenticated

    @property
    def slider_challenge_id(self):
        return getattr(self._active, 'slider_challenge_id', '') or ''

    def slider_challenge(self):
        fn = getattr(self._active, 'slider_challenge', None)
        return fn() if fn else None

    def sms_status(self, *, reused=False):
        status = dict(self._active.sms_status(reused=reused))
        status.pop('login_method', None)
        status.pop('device', None)
        return status

    def export_context(self):
        context = dict(self._active.export_context() or {})
        context['login_method'] = self._channel
        return context

    # -- 发码 / 登录 --
    def send_sms(self, phone: str):
        if not isinstance(phone, str) or not re.fullmatch(r'1[3-9][0-9]{9}', phone):
            raise AppLoginError('请输入正确的 11 位手机号。')
        # 统一冷却：与通道/成败无关，同号 60 秒内只尝试一轮发码。
        retry_after = ceil(SMS_COOLDOWN_SECONDS - (time.monotonic() - self._last_attempt_at))
        if self._last_attempt_at and retry_after > 0 and phone == self._last_attempt_phone:
            raise AppLoginError('验证码发送间隔为 60 秒，请稍候。',
                                code='SMS_COOLDOWN', retry_after=retry_after)
        self._last_attempt_at = time.monotonic()
        self._last_attempt_phone = phone
        # 每次发码重新从主通道开始（上次回退不粘住本会话）
        self._active = self._primary
        self._channel = LOGIN_METHOD
        self._last_attempt_at = 0.0
        self._last_attempt_phone = ''
        try:
            return self.sms_status_from(self._primary.send_sms(phone))
        except Exception as exc:
            if isinstance(exc, AppLoginError) and exc.code in _NO_FALLBACK_SEND_CODES:
                raise
            fallback = self._fallback_factory()
            # 备用通道重新发码：验证码只认备用通道，登录也走备用通道。
            try:
                status = fallback.send_sms(phone)
            except AppLoginError as fb_exc:
                raise AppLoginError(
                    f'{fb_exc}（主通道亦失败：{exc}）',
                    code=fb_exc.code, retry_after=fb_exc.retry_after,
                    challenge=fb_exc.challenge) from fb_exc
            self._active = fallback
            self._channel = WORKSPACE_METHOD
            return self.sms_status_from(status)

    def sms_status_from(self, status):
        status = dict(status or {})
        status.pop('login_method', None)
        status.pop('device', None)
        return status

    def login(self, phone: str, code: str, *, risk_token='', challenge_id='') -> str:
        try:
            return self._active.login(phone, code, risk_token=risk_token,
                                      challenge_id=challenge_id)
        except AppLoginError as exc:
            if (self._channel == LOGIN_METHOD
                    and exc.code not in _CODE_ERROR_CODES
                    and exc.code != 'SMS_EXPIRED'):
                # 不自动重发短信、不跨通道试验证码；让用户重新获取，
                # 下一次发码会按发码策略自动选择可用通道。
                raise AppLoginError(
                    f'{exc} 本次登录未完成，请重新获取验证码后再试。',
                    code=exc.code, retry_after=exc.retry_after,
                    challenge=exc.challenge) from exc
            raise



def cmcc12_refresh(snapshot: dict, *, transport=None) -> dict:
    """cmcc12 账号续期：优先 autoLogin 铸新票，返回新 cookie/context/profile。

    snapshot 为 UnifiedLogins.credentials() 快照。失败抛 AppCredentialError，
    调用方（session_coordinator）回退工作站 refresh。
    transport 仅供测试注入：transport('autologin', phone, identity) -> cookie str。
    """
    _ensure_configured()
    context = snapshot.get('app_context') or {}
    cmcc12 = context.get('cmcc12') or {}
    identity = dict(cmcc12.get('identity') or {})
    phone = snapshot.get('phone') or ''
    if not identity.get('xk') or not phone:
        raise AppCredentialError('账号缺少设备身份，无法自动续期。')
    if transport is not None:
        cookie = transport('autologin', phone, copy.deepcopy(identity))
    else:
        cookie = _autologin_cookie(phone, identity)
    if not cookie or 'JSESSIONID=' not in cookie:
        raise AppCredentialError('自动续期未返回有效会话。')
    new_context = copy.deepcopy(context)
    new_context['refreshed_at'] = time.time()
    new_context['login_method'] = LOGIN_METHOD
    return {'cookie': cookie, 'app_context': new_context,
            'profile': dict(snapshot.get('profile') or {})}


def _autologin_cookie(phone: str, identity: dict) -> str:
    """用 cmcc_apptoken_sim.build_autologin + http_req 铸新 app_token。

    identity 只有 TOP_FIELDS 等字段时，envelope 其余字段由 build_autologin
    以 params 原样带入；与真机完整 envelope 的兼容性未经真实账号验证，
    失败由调用方回退工作站 refresh（90000/refreshToken）。
    """
    from . import cmcc_apptoken_sim as sim

    params = {k: v for k, v in identity.items()
              if k not in ('key', 'pool_key', 'label', 'origin', 'with_devtoken') and v != ''}
    params.setdefault('reqBody', {})
    req = sim.build_autologin(params, phone)
    status, headers, _body = sim.http_req('POST', req['url'], req['headers'],
                                          req['body'].encode())
    sc = sim.get_setcookies(headers)
    jsid = re.search(r'JSESSIONID=([^;,]+)', sc or '')
    uid = re.search(r'(?:^|[;,]\s*)UID=([^;,]+)', sc or '')
    ticket = re.search(r'ticketID=([^;,]+)', sc or '')
    if status != 200 or not jsid or not uid:
        raise AppCredentialError(f'自动续期失败（HTTP {status}）。')
    return (f'JSESSIONID={jsid.group(1)}; UID={uid.group(1)}; '
            f'Comment=SessionServer-unity; Path=/;HTTPOnly; '
            f'ticketID={ticket.group(1) if ticket else "POD9"}; Secure')
