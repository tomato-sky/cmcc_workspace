import { apiRequest } from '../core/http';

export interface DramaTask {
  taskId: string;
  name?: string;
  description?: string;
  earnOpportunity?: number;
  taskStage?: string;
  qualification?: string;
  automatic?: boolean;
  reason?: string;
}

export interface DramaInvitePrize {
  id: number | string;
  name?: string;
  stage?: string | number;
  useStatus?: string;
}

export interface DramaObservation {
  queried_at?: string;
  remaining?: { remain?: number };
  video?: { doneDayCount?: number; canDayCount?: number; doneWeekCount?: number; canWeekCount?: number };
  tasks?: DramaTask[];
  invite?: { count?: number; available?: boolean; session?: unknown; prizes?: DramaInvitePrize[] };
  prizes?: { prizeName?: string; name?: string; winAt?: string; winTime?: string; createTime?: string }[];
}

export interface DramaAccount {
  id: string;
  name?: string;
  phone_masked?: string;
  status?: string;
  running?: boolean;
  refreshing?: boolean;
  pending?: boolean;
  message?: string;
  membership?: { services?: { name?: string; fee?: string; status?: string }[]; message?: string } | null;
  observation?: DramaObservation | null;
  records?: { at?: string; state?: string; message?: string }[];
}

export interface DramaStatus {
  accounts: DramaAccount[];
  campaign: {
    active: boolean;
    ended?: boolean;
    start_at?: string;
    end_at?: string;
    title?: string;
    announcement?: string;
    rules?: string;
    signin_paused?: boolean;
    server_time?: string;
  };
  settings: { enabled: boolean; video_enabled: boolean; task_time: string; draw_time: string };
  server_time?: string;
}

export function fetchDramaStatus(): Promise<DramaStatus> {
  return apiRequest<DramaStatus>('/api/sunday-drama/status');
}

export function runDrama(
  id: string | null,
  kind: 'refresh' | 'tasks' | 'video' | 'draw' | 'task' | 'invite_claim',
  extra: Record<string, unknown> = {},
): Promise<{ message?: string }> {
  return apiRequest<{ message?: string }>('/api/sunday-drama/run', {
    body: { id, kind, ...extra },
  });
}

export function saveDramaSettings(
  settings: DramaStatus['settings'],
): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>('/api/sunday-drama/settings', { body: settings });
}

export function fetchDramaMembership(id: string): Promise<NonNullable<DramaAccount['membership']>> {
  return apiRequest<NonNullable<DramaAccount['membership']>>('/api/sunday-drama/membership', {
    body: { id },
  });
}

export function fetchDramaInvite(
  id: string,
): Promise<{ command?: unknown; url?: string; poster_url?: string }> {
  return apiRequest<{ command?: unknown; url?: string; poster_url?: string }>(
    '/api/sunday-drama/invite',
    { body: { id } },
  );
}
