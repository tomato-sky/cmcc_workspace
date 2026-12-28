import { apiRequest } from '../core/http';

export interface DailyCallPrize {
  name?: string;
  status?: string;
  received_at?: string;
}

export interface DailyCallResult {
  at?: string;
  code?: string;
  message?: string;
  state?: string;
}

export interface DailyCallObservation {
  date?: string;
  signed?: boolean;
  eligible?: boolean;
  finished?: boolean;
  join_status?: string;
  prize_state?: string;
  prizes?: DailyCallPrize[];
  remaining?: number;
  button?: string;
}

export interface DailyCallLedgerCell {
  date: string;
  day: number;
  prize?: string;
  state?: string;
  at?: string;
  done?: number;
  total?: number;
}

export interface DailyCallRecord {
  at?: string;
  code?: string;
  message?: string;
  state?: string;
}

export interface DailyCallAccount {
  id: string;
  name?: string;
  phone_masked?: string;
  status?: string;
  observation?: DailyCallObservation;
  last_result?: DailyCallResult;
  ledger?: DailyCallLedgerCell[];
  records?: DailyCallRecord[];
  next_run?: string;
  running?: boolean;
  activity_login_required?: boolean;
}

export interface DailyCallSettings {
  enabled: boolean;
  start_time: string;
  repeat_count: number;
  interval_seconds: number;
}

export interface DailyCallCampaign {
  active: boolean;
  ended: boolean;
  start_at?: string;
  end_at?: string;
  title?: string;
  rules_text?: string;
  server_time?: string;
}

export interface DailyCallCalendarCell {
  date: string;
  day: number;
  prize: string;
  state: string;
  done: number;
  total: number;
  miss?: number;
}

export interface DailyCallStatus {
  accounts: DailyCallAccount[];
  settings: DailyCallSettings;
  campaign: DailyCallCampaign;
  calendar: Record<string, DailyCallCalendarCell>;
  months: string[];
  month: string;
  server_time?: string;
  warning?: string;
}

export function fetchDailyCallStatus(month?: string): Promise<DailyCallStatus> {
  const query = month ? `?month=${encodeURIComponent(month)}` : '';
  return apiRequest<DailyCallStatus>(`/api/daily-call/status${query}`);
}

export function runDailyCall(
  id: string,
  kind: 'refresh' | 'signin',
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/daily-call/run', {
    body: { id, kind },
  });
}

export function refreshDailyCall(): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/daily-call/refresh', { body: {} });
}

export function saveDailyCallSettings(
  settings: DailyCallSettings,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/daily-call/settings', {
    body: settings,
  });
}

export function fetchDailyCallMeta(): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/daily-call/meta');
}
