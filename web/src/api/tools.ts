import { apiRequest } from '../core/http';

// 账号管理页签接口：账号墙、导入、换票、执行调用、三网登录、解密与诊断。
// 只回显脱敏信息（手机号/xk 均为脱敏值），完整凭据不离开本机服务。

export interface ToolAccount {
  id: string;
  name?: string;
  phone_masked?: string;
  status?: string;
  status_text?: string;
  province_code?: string;
  city_code?: string;
  has_xk?: boolean;
  xk_mask?: string;
  has_session?: boolean;
  refresh_count?: number;
  source?: string;
  last_action?: string;
  last_note?: string;
  created_at?: string | number;
  checked_at?: string | number;
}

export interface ToolAccountStats {
  total: number;
  ok: number;
  pending: number;
  invalid: number;
}

export interface ToolAccountsResponse {
  accounts: ToolAccount[];
  stats: ToolAccountStats;
}

export interface ToolImportPayload {
  xk: string;
  body_b64: string;
  har_text: string;
  phone: string;
  province: string;
  city: string;
  name: string;
}

export interface ToolImportResponse {
  ok: boolean;
  message?: string;
  account?: ToolAccount;
}

export interface ToolRefreshResultItem {
  id: string;
  phone_masked?: string;
  ok: boolean;
  error?: string;
}

export interface ToolRefreshResponse {
  ok: boolean;
  total: number;
  success: number;
  results: ToolRefreshResultItem[];
  message?: string;
  error?: string;
}

export interface ToolRunResponse {
  ok: boolean;
  status?: number | string;
  result?: unknown;
  error?: string;
}

export interface ToolMessageResponse {
  ok: boolean;
  message?: string;
  error?: string;
  account?: ToolAccount;
  [key: string]: unknown;
}

export interface ToolDecryptField {
  k: string;
  v: unknown;
  kind?: string;
}

export interface ToolDecryptResponse {
  ok: boolean;
  fields: ToolDecryptField[];
  error?: string;
  message?: string;
}

export interface ToolDiagCheck {
  name: string;
  ok: boolean;
  detail?: string;
}

export interface ToolDiagResponse {
  ok: boolean;
  checks: ToolDiagCheck[];
}

export type ToolSessionAction = 'sid' | 'h5' | 'userinfo';

export interface ToolSessionResponse {
  ok: boolean;
  result?: unknown;
  error?: string;
}

export function fetchToolAccounts(): Promise<ToolAccountsResponse> {
  return apiRequest<ToolAccountsResponse>('/api/tools/accounts');
}

export function importToolAccount(payload: ToolImportPayload): Promise<ToolImportResponse> {
  return apiRequest<ToolImportResponse>('/api/tools/accounts/import', { body: payload });
}

// 不传 id 表示对全部账号换票。
export function refreshToolAccounts(id?: string): Promise<ToolRefreshResponse> {
  return apiRequest<ToolRefreshResponse>('/api/tools/accounts/refresh', {
    body: id ? { id } : {},
  });
}

export function runToolAccount(payload: { id: string; act_url: string }): Promise<ToolRunResponse> {
  return apiRequest<ToolRunResponse>('/api/tools/accounts/run', { body: payload });
}

export function sendThreeNetworkSms(payload: { phone: string }): Promise<ToolMessageResponse> {
  return apiRequest<ToolMessageResponse>('/api/tools/three-network/send', { body: payload });
}

export function loginThreeNetwork(payload: {
  phone: string;
  code: string;
  name: string;
}): Promise<ToolMessageResponse> {
  return apiRequest<ToolMessageResponse>('/api/tools/three-network/login', { body: payload });
}

// app-token 导出：文件即凭据，走 POST+CSRF 后以 Blob 下载（不用 GET 直链）。
export async function downloadAppTokenFile(id?: string): Promise<void> {
  const payload = await apiRequest<Record<string, unknown>>('/api/tools/app-token-file', {
    body: id ? { id } : {},
  });
  const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'app_token.json';
  a.click();
  URL.revokeObjectURL(url);
}

export function decryptToolBody(payload: { body_b64: string }): Promise<ToolDecryptResponse> {
  return apiRequest<ToolDecryptResponse>('/api/tools/decrypt', { body: payload });
}

export function fetchToolDiag(): Promise<ToolDiagResponse> {
  return apiRequest<ToolDiagResponse>('/api/tools/diag');
}

export function fetchToolSession(payload: {
  id: string;
  action: ToolSessionAction;
  act_url: string;
}): Promise<ToolSessionResponse> {
  return apiRequest<ToolSessionResponse>('/api/tools/account/session', { body: payload });
}

// 设备身份探测：结果形状由后端决定，前端只展示 message/detail 摘要。
export function probeDevicePool(): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/device-pool/probe', { body: {} });
}
