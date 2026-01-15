export type DeviceSummary = {
  id: string;
  hostname?: string | null;
  status?: string | null;
  last_seen_at?: string | null;
  last_check_in_at?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
  health?: {
    last_check_in_at?: string | null;
    error_rate_24h?: number | null;
    failed_runs_24h?: number | null;
    last_run_at?: string | null;
  } | null;
  [key: string]: unknown;
};

export type DeviceListResponse = {
  items?: DeviceSummary[];
  total?: number;
};

export type PolicySummary = {
  id: string;
  name?: string | null;
  updated_at?: string | null;
  created_at?: string | null;
  [key: string]: unknown;
};

export type PolicyListResponse = {
  items?: PolicySummary[];
  total?: number;
};

export type MaintenanceRunRecord = {
  id: string;
  executed_at: string;
  dry_run: boolean;
  keep_days: number;
  keep_runs_per_device: number;
  result: unknown;
};

export type AuditSearchFilters = {
  tenantId?: string | null;
  actor?: string | null;
  action?: string | null;
  targetType?: string | null;
  targetId?: string | null;
  q?: string | null;
  from: string;
  to: string;
};
