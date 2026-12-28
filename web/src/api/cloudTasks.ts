import { apiRequest } from '../core/http';

export interface CloudTaskItem {
  id: number;
  name?: string;
  category?: string;
  done?: boolean;
  cloud_num?: number | null;
  reason?: string;
  state?: string;
  limit_type?: string;
}

export interface CloudObservation {
  today_signed?: boolean;
  total: number;
  month_days: number;
  sign_count: number;
  pending_rewards?: unknown[];
  tasks?: CloudTaskItem[];
  queried_at?: string;
}

export interface CloudAccount {
  id: string;
  name?: string;
  phone_masked?: string;
  status?: string;
  running?: boolean;
  refreshing?: boolean;
  pending?: boolean;
  pending_keys?: string[];
  observation?: CloudObservation;
  device_ready?: boolean;
  device_summary?: { prefix?: string; created_at?: string };
  records?: { at?: string; state?: string; message?: string }[];
}

export interface CloudSettings {
  enabled: boolean;
  run_time: string;
  enable_task_522: boolean;
  enable_task_620: boolean;
}

export interface CloudStatus {
  accounts: CloudAccount[];
  settings: CloudSettings;
  campaign?: Record<string, unknown>;
  server_time?: string;
  warning?: string;
}

export interface SurveySchema {
  qnrId?: string;
  questions: { id: string; index: number; name: string; required?: boolean; tags?: string[]; type?: string }[];
}

export interface SurveyAnswers {
  score: number;
  improvements: string[];
  other: string;
  suggestion: string;
  follow_up: boolean;
}

export function fetchCloudStatus(): Promise<CloudStatus> {
  return apiRequest<CloudStatus>('/api/cloud-tasks/status');
}

export function runCloudTask(
  kind: 'refresh' | 'device' | 'cleanup' | 'sign' | 'tasks' | 'all' | 'task_522',
  id?: string | null,
): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/cloud-tasks/run', {
    body: { id: id ?? null, kind },
  });
}

export function saveCloudSettings(settings: CloudSettings): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/cloud-tasks/settings', { body: settings });
}

export function fetchSurveySchema(): Promise<SurveySchema> {
  return apiRequest<SurveySchema>('/api/cloud-tasks/survey');
}

export function submitSurvey(id: string, answers: SurveyAnswers): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/cloud-tasks/survey', { body: { id, answers } });
}
