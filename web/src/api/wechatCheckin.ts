import { apiRequest } from '../core/http';

export interface WechatCheckinPrize {
  name?: string;
  status?: string;
}

export interface WechatCheckinRecord {
  time?: string;
  at?: string;
  state?: string;
  message?: string;
}

export interface WechatCheckinAccount {
  id: string;
  label?: string;
  phone_masked?: string;
  status?: string;
  activity_state?: string;
  today_signed?: boolean;
  cycle_complete?: boolean;
  marked_times?: number;
  total_times?: number;
  prizes?: WechatCheckinPrize[];
  last_at?: string;
  message?: string;
  next_run_at?: string;
  records?: WechatCheckinRecord[];
  activity_login_required?: boolean;
}

export interface WechatCheckinReference {
  id: string;
  label?: string;
  phone_masked?: string;
}

export interface WechatCheckinStatus {
  accounts: WechatCheckinAccount[];
  independent?: boolean;
  settings: { enabled: boolean; time: string };
  shared_references?: WechatCheckinReference[];
  server_time?: string;
  warning?: string;
}

export function fetchWechatCheckinStatus(): Promise<WechatCheckinStatus> {
  return apiRequest<WechatCheckinStatus>('/api/checkin-wechat/status');
}

export function runWechatCheckin(
  id: string,
  kind: 'refresh' | 'signin',
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/checkin-wechat/run', { body: { id, kind } });
}

export function addWechatCheckinAccount(payload: {
  phone: string;
  label: string;
  shared_id: string;
}): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/checkin-wechat/accounts', { body: payload });
}

export function removeWechatCheckinAccount(id: string): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/checkin-wechat/accounts/remove', { body: { id } });
}

export function saveWechatCheckinSettings(payload: {
  enabled: boolean;
  time: string;
}): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/checkin-wechat/settings', { body: payload });
}

export function sendWechatCheckinSms(id: string): Promise<{ message?: string; retry_after?: number }> {
  return apiRequest<{ message?: string; retry_after?: number }>('/api/checkin-wechat/sms', {
    body: { id },
  });
}

export function loginWechatCheckin(id: string, code: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/checkin-wechat/login', { body: { id, code } });
}
