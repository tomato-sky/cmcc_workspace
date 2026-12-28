import { apiRequest } from '../core/http';

export interface KoulingPrize {
  prizeName?: string;
  winTime?: string;
  lxWord?: string;
  useStatus?: string;
}

export interface KoulingAccount {
  id: string;
  name?: string;
  phone_masked?: string;
  status?: string;
  running?: boolean;
  pending?: boolean;
  pending_detail?: { word?: string } | null;
  saved_word?: { word?: string; date?: string; token_ready?: boolean } | null;
  observation?: {
    code?: string;
    state_label?: string;
    word?: string;
    preview_word?: string;
    next_hint?: string;
    queried_at?: string;
    win_records?: KoulingPrize[];
    history_records?: KoulingPrize[];
  } | null;
  records?: { at?: string; state?: string; message?: string }[];
}

export interface KoulingStatus {
  accounts: KoulingAccount[];
  campaign: { active: boolean; ended?: boolean; title?: string; rules?: string; server_time?: string };
  settings: { enabled: boolean; fetch_time: string; submit_time: string; repeat_count: number; interval: number };
  server_time?: string;
  warning?: string;
}

export function fetchKoulingStatus(): Promise<KoulingStatus> {
  return apiRequest<KoulingStatus>('/api/lingxi-kouling/status');
}

export function runKouling(
  kind: 'refresh' | 'prepare' | 'claim' | 'burst',
  id?: string | null,
): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/lingxi-kouling/run', {
    body: { id: id ?? null, kind },
  });
}

export function saveKoulingSettings(
  settings: Partial<KoulingStatus['settings']>,
): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/lingxi-kouling/settings', { body: settings });
}
