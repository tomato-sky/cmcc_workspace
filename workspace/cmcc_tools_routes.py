"""兼容垫片：账号管理页内工具接口在 features.account_tools。"""
from features.account_tools.routes import register_account_tools

register_cmcc_tools = register_account_tools
