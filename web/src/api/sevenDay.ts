import { apiRequest } from '../core/http';

export interface SevenDayAccount {
  id: string;
  name?: string;
  phone_masked?: string;
  status?: string;
  running?: boolean;
  message?: string;
  last_run?: string | null;
  next_run?: string | null;
  retry_message?: string;
  retry_exhausted?: boolean;
  activity_login_required?: boolean;
  observation?: {
    eligible?: boolean;
    checked_today?: boolean;
    completed?: boolean;
    claimed?: boolean;
    days?: number | null;
    total_amount?: number | null;
    chances?: number | null;
    draw_prize?: unknown;
    message?: string;
    error?: string;
  };
}

export interface SevenDayStatus {
  accounts: SevenDayAccount[];
  campaign: {
    active: boolean;
    ended: boolean;
    sold_out?: boolean;
    title?: string;
    start_at?: string;
    end_at?: string;
    rules_text?: string;
    notice?: string;
    end_reason?: string;
    server_time?: string;
  };
  settings: {
    signin_enabled: boolean;
    signin_time: string;
    draw_enabled: boolean;
    burst_count: number;
    burst_interval: number;
    retry_interval_minutes: number;
    max_attempts: number;
  };
  warning?: string;
}

export function fetchSevenDayStatus(): Promise<SevenDayStatus> {
  return apiRequest<SevenDayStatus>('/api/seven-day/status');
}

export function runSevenDay(id: string, kind: 'refresh' | 'signin' | 'draw'): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/seven-day/run', { body: { id, kind } });
}

export function saveSevenDaySettings(settings: SevenDayStatus['settings']): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/seven-day/settings', { body: settings });
}

export function sendSevenDaySms(id: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/seven-day/sms', { body: { id } });
}

export function claimSevenDay(id: string, code: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/seven-day/claim', { body: { id, code } });
}
