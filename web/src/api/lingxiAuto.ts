import { apiRequest } from '../core/http';

export interface LingxiGuessOption {
  txt: string;
  return_txt?: string;
}

export interface LingxiGuessEarly {
  ok?: boolean;
  date?: string;
  word?: string;
  error?: string;
}

export interface LingxiGuessRow {
  id: string;
  phone?: string;
  clue?: string;
  options?: LingxiGuessOption[];
  early?: LingxiGuessEarly | null;
  answer?: string;
  reply?: string;
  error?: string;
  qualified?: boolean;
  status?: string;
  date?: string;
  updated_at?: string;
}

export interface LingxiGuessRecent {
  id: string;
  date: string;
  phone?: string;
  qualified?: boolean;
  status?: string;
  error?: string;
  answer?: string;
}

export interface LingxiGuessLog {
  at: string;
  text: string;
}

export interface LingxiGuessSettings {
  enabled: boolean;
  auto_answer: boolean;
  run_time: string;
  weekdays: number[];
}

export interface LingxiGuessStatus {
  is_activity_day: boolean;
  is_run_day: boolean;
  now: string;
  today: string;
  weekday: number;
  rows: LingxiGuessRow[];
  recent: LingxiGuessRecent[];
  settings: LingxiGuessSettings;
  log: LingxiGuessLog[];
}

export interface LingxiClaimCampaign {
  active: boolean;
  ended: boolean;
  title?: string;
  rules?: string;
  server_time?: string;
}

export interface LingxiClaimSaved {
  date?: string;
  word?: string;
}

export interface LingxiClaimObs {
  code?: string | null;
  label?: string | null;
  word?: string | null;
  queried_at?: string | null;
}

export interface LingxiClaimLast {
  at?: string | null;
  code?: string | null;
  message?: string;
  state?: string | null;
}

export interface LingxiClaimAuto {
  code?: string | null;
  complete?: boolean | null;
  date?: string | null;
  retry_at?: string | null;
}

export interface LingxiClaimRow {
  id: string;
  phone?: string;
  status?: string;
  saved?: LingxiClaimSaved | null;
  obs?: LingxiClaimObs;
  last?: LingxiClaimLast;
  auto?: LingxiClaimAuto;
}

export interface LingxiClaimSettings {
  enabled: boolean;
  fetch_time: string;
  submit_time: string;
  repeat_count: number;
  interval: number;
}

export interface LingxiClaimStatus {
  campaign: LingxiClaimCampaign;
  rows: LingxiClaimRow[];
  settings: LingxiClaimSettings;
  server_time?: string;
  warning?: string;
}

export interface LingxiAutoStatus {
  guess: LingxiGuessStatus;
  claim: LingxiClaimStatus;
}

export function fetchLingxiAutoStatus(): Promise<LingxiAutoStatus> {
  return apiRequest<LingxiAutoStatus>('/api/lingxi-auto/status');
}

export function runLingxiGuess(id?: string): Promise<{ records: LingxiGuessRow[] }> {
  return apiRequest<{ records: LingxiGuessRow[] }>('/api/lingxi-auto/guess-run', {
    body: id ? { id } : {},
  });
}

export function answerLingxiGuess(id: string, option: number): Promise<{ record: LingxiGuessRow }> {
  return apiRequest<{ record: LingxiGuessRow }>('/api/lingxi-auto/guess-answer', {
    body: { id, option },
  });
}

export function saveLingxiGuessSettings(
  settings: Partial<LingxiGuessSettings>,
): Promise<{ settings: LingxiGuessSettings }> {
  return apiRequest<{ settings: LingxiGuessSettings }>('/api/lingxi-auto/guess-settings', {
    body: settings,
  });
}

export function runLingxiKouling(
  kind: 'refresh' | 'prepare' | 'claim' | 'burst',
  id?: string,
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/lingxi-auto/kouling-run', {
    body: id ? { id, kind } : { kind },
  });
}

export function saveLingxiKoulingSettings(
  settings: Partial<LingxiClaimSettings>,
): Promise<{ settings: LingxiClaimSettings }> {
  return apiRequest<{ settings: LingxiClaimSettings }>('/api/lingxi-auto/kouling-settings', {
    body: settings,
  });
}
