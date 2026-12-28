"""cmcc12 登录能力（Yi 提供）整合包。

协议模块（cmcc_app2/cmcc_sms/cmcc_apptoken_sim 等）为 cmcc12 原代码，
仅做相对导入与状态目录适配；与工作站共享账号池的对接在 adapter.py。
cmcc12 自带面板（cmcc_web）未带入。
"""
from .adapter import (  # noqa: F401
    Cmcc12LoginSession,
    UnifiedLoginSession,
    configure,
    device_pool_status,
    device_import_har,
    device_synth,
    device_delete,
    device_rotate,
    cmcc12_refresh,
    LOGIN_METHOD,
)
