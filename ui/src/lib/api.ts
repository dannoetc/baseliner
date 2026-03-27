import { clearSession, loadSession } from './auth'
import { apiBaseUrl } from './config'

export type ApiError = {
  status: number
  detail: any
}

export type TenantSummary = {
  id: string
  name: string
  [key: string]: any
}

export type RunSummary = {
  id: string
  device_id?: string | null
  kind?: string | null
  status?: string | null
  started_at?: string | null
  ended_at?: string | null
  agent_version?: string | null
  summary?: Record<string, unknown>
  validation_mode?: string | null
  drift_suspected?: boolean | null
  last_full_sweep_at?: string | null
  last_observed_state_hash?: string | null
  logs_count?: number | null
}

export type RunsListResponse = {
  items: RunSummary[]
  limit: number
  offset: number
  total: number
}

export type RunsListParams = {
  limit?: number
  offset?: number
  device_id?: string
  status?: string
  kind?: string
  start_ts?: string
  end_ts?: string
}

export type DashboardWindow = '24h' | '7d'

/**
 * @deprecated Use Incident Center workflow types and endpoints (`IncidentCenterFilterStatus`).
 */
export type DashboardTriageStatus = 'open' | 'acknowledged' | 'snoozed' | 'resolved' | 'all'

/**
 * @deprecated Use Incident Center severity filters and endpoints (`IncidentSeverity`).
 */
export type DashboardTriageSeverity = 'critical' | 'warning' | 'info' | 'all'

/**
 * @deprecated Use `IncidentCenterIncident`.
 */
export type DashboardTriageIncident = {
  incident_id: string
  incident_key: string
  incident_type: string
  severity: 'Critical' | 'Warning' | 'Info'
  title: string
  detail: string
  priority_score: number
  entity: {
    device_id?: string | null
    run_id?: string | null
    hostname?: string | null
  }
  evidence: {
    event_ts?: string | null
    failed_runs_24h?: number
    stale_minutes?: number | null
    exposure_opened_at?: string | null
    exposure_duration_seconds?: number | null
    latest_proof_record_id?: string | null
    proof_record_count?: number
  }
  workflow: {
    status: DashboardTriageStatus
    assignee?: string | null
    assignee_user_id?: string | null
    assignee_display_name?: string | null
    assignee_email?: string | null
    snoozed_until?: string | null
    note?: string | null
    last_action_by?: string | null
    last_action_at?: string | null
  }
}

export type DashboardTriageListResponse = {
  items: DashboardTriageIncident[]
  total: number
  limit: number
  offset: number
  summary: Record<string, number>
}

/**
 * @deprecated Use Incident Center action endpoint (`postIncidentCenterAction`).
 */
export type DashboardTriagePatchRequest = {
  action: 'acknowledge' | 'snooze' | 'assign' | 'resolve' | 'reopen'
  assignee_user_id?: string
  snoozed_until?: string
  note?: string
}

export type ResponseItemSummary = {
  response_id: string
  source_type: 'incident'
  incident_id: string
  title: string
  detail: string
  severity: string
  status: string
  assignee?: string | null
  assignee_user_id?: string | null
  assignee_display_name?: string | null
  assignee_email?: string | null
  device_id?: string | null
  hostname?: string | null
  route: string
  updated_at?: string | null
}

export type ResponseTimelineEvent = {
  event_id: string
  incident_id?: string | null
  event_type: string
  title: string
  detail?: string | null
  route?: string | null
  actor?: string | null
  created_at: string
}

export type IncidentWorkflowStatus = 'open' | 'acknowledged' | 'silenced' | 'resolved' | 'all'
export type IncidentCenterFilterStatus = IncidentWorkflowStatus | 'active'

export type IncidentSeverity = 'critical' | 'warning' | 'info' | 'all'

export type IncidentItem = {
  incident_id: string
  incident_key: string
  incident_type: string
  severity: 'Critical' | 'Warning' | 'Info'
  title: string
  detail: string
  priority_score: number
  entity: {
    device_id?: string | null
    run_id?: string | null
    hostname?: string | null
  }
  evidence: {
    event_ts?: string | null
    failed_runs_24h?: number
    stale_minutes?: number | null
    exposure_opened_at?: string | null
    exposure_duration_seconds?: number | null
    latest_proof_record_id?: string | null
    proof_record_count?: number
  }
  workflow: {
    status: Exclude<IncidentWorkflowStatus, 'all'>
    assignee?: string | null
    assignee_user_id?: string | null
    assignee_display_name?: string | null
    assignee_email?: string | null
    silenced_until?: string | null
    note?: string | null
    last_action_by?: string | null
    last_action_at?: string | null
  }
}

export type IncidentListResponse = {
  items: IncidentItem[]
  total: number
  limit: number
  offset: number
  summary: Record<string, number>
}

export type IncidentSummaryResponse = {
  summary: Record<string, number>
}

export type IncidentPatchRequest = {
  action: 'acknowledge' | 'silence' | 'assign' | 'resolve' | 'reopen' | 'unsilence'
  assignee_user_id?: string
  silenced_until?: string
  note?: string
}

export type IncidentCenterState =
  | 'new'
  | 'triaging'
  | 'acknowledged'
  | 'in_progress'
  | 'monitoring'
  | 'resolved'
  | 'closed'
  | 'suppressed'
  | string

export type IncidentCenterIncident = {
  incident_id: string
  incident_key: string
  incident_type: string
  incident_class: string
  state: IncidentCenterState
  severity: 'Critical' | 'Warning' | 'Info'
  priority_score: number
  confidence_score: number
  title: string
  detail: string
  entity: {
    device_id?: string | null
    run_id?: string | null
    hostname?: string | null
  }
  evidence: {
    event_ts?: string | null
    failed_runs_24h?: number
    stale_minutes?: number | null
    exposure_opened_at?: string | null
    exposure_duration_seconds?: number | null
    latest_proof_record_id?: string | null
    proof_record_count?: number
  }
  workflow: {
    status: string
    assignee?: string | null
    assignee_user_id?: string | null
    assignee_display_name?: string | null
    assignee_email?: string | null
    silenced_until?: string | null
    note?: string | null
    last_action_by?: string | null
    last_action_at?: string | null
  }
}

export type IncidentCenterEvidencePack = {
  source: string
  title: string
  summary: string
  data: Record<string, unknown>
}

export type IncidentCenterRemediationRecommendation = {
  remediation_id: string
  resource_type: string
  resource_id: string
  title: string
  reason: string
  binding_source?: string
  confidence: number
}

export type RemediationActionSpec = {
  action_id?: string | null
  action_type: 'script' | 'api' | 'command'
  title?: string | null
  enabled?: boolean
  timeout_seconds?: number | null
  script_id?: string | null
  params?: Record<string, unknown>
  api_action?: string | null
  api_params?: Record<string, unknown>
  command_type?: string | null
  command_payload?: Record<string, unknown>
}

export type IncidentCenterActionRecord = {
  action_id: string
  incident_id: string
  action_type: string
  actor_id?: string | null
  actor_type: string
  reason?: string | null
  note?: string | null
  payload: Record<string, unknown>
  result: Record<string, unknown>
  remediation_run_id?: string | null
  playbook_run_id?: string | null
  created_at: string
}

export type IncidentCenterIncidentListResponse = {
  items: IncidentCenterIncident[]
  total: number
  limit: number
  offset: number
  summary: Record<string, number>
}

export type IncidentCenterIncidentDetailResponse = {
  incident: IncidentCenterIncident
  evidence_packs: IncidentCenterEvidencePack[]
  recommendations: IncidentCenterRemediationRecommendation[]
  action_history: IncidentCenterActionRecord[]
}

export type IncidentCenterTimelineEvent = {
  ts: string
  type: string
  actor?: string | null
  message: string
  data: Record<string, unknown>
}

export type IncidentCenterTimelineResponse = {
  items: IncidentCenterTimelineEvent[]
}

export type IncidentCenterActionRequest = {
  action_type:
    | 'acknowledge'
    | 'assign'
    | 'suppress'
    | 'resolve'
    | 'reopen'
    | 'add_note'
    | 'execute_remediation'
  assignee_user_id?: string
  note?: string
  suppress_until?: string
  remediation_id?: string
  resource_type?: string
  resource_id?: string
  params?: Record<string, unknown>
  reason?: string
}

export type IncidentCenterActionResponse = {
  incident: IncidentCenterIncident
  queued_remediation_run_id?: string | null
  queued_playbook_run_id?: string | null
  message: string
}

export type IncidentCenterActionQueueItem = {
  item_id: string
  item_type: 'approval' | 'human_action' | 'critical_incident'
  title: string
  severity: string
  status: string
  incident_id?: string | null
  remediation_run_id?: string | null
  playbook_run_id?: string | null
  device_id?: string | null
  target_label?: string | null
  assignee?: string | null
  requested_by?: string | null
  created_at: string
  updated_at: string
  reason?: string | null
}

export type IncidentCenterActionQueueResponse = {
  items: IncidentCenterActionQueueItem[]
  total: number
}

export type IncidentCenterQueueDecisionRequest = {
  note?: string
}

export type IncidentCenterQueueDecisionResponse = {
  item: IncidentCenterActionQueueItem
  message: string
}

export type PolicyBulkActionRequest = {
  action: 'activate' | 'deactivate' | 'delete'
  policy_ids: string[]
}

export type PolicyBulkActionResponse = {
  action: 'activate' | 'deactivate' | 'delete'
  requested: number
  matched: number
  updated: number
  deleted: number
  not_found_ids: string[]
}

export type RemediationCatalogItem = {
  remediation_id: string
  resource_type: string
  resource_id: string
  title: string
  enabled: boolean
  actions: RemediationActionSpec[]
  executor_type: string
  risk_level: string
  fix_script_id?: string | null
  fix_params_json: Record<string, unknown>
  created_by?: string | null
  created_at: string
  updated_at: string
}

export type RemediationCatalogListResponse = {
  items: RemediationCatalogItem[]
  total: number
}

export type RemediationCatalogCreate = {
  resource_type: string
  resource_id: string
  actions?: RemediationActionSpec[]
  fix_script_id?: string | null
  fix_params_json?: Record<string, unknown>
  enabled?: boolean
}

export type RemediationCatalogPatch = {
  actions?: RemediationActionSpec[]
  fix_script_id?: string | null
  fix_params_json?: Record<string, unknown>
  enabled?: boolean
}

export type RemediationBinding = {
  binding_id: string
  trigger_type: string
  trigger_value: string
  remediation_id: string
  resource_type: string
  resource_id: string
  enabled: boolean
  priority: number
  conditions: Record<string, unknown>
}

export type RemediationBindingListResponse = {
  items: RemediationBinding[]
  total: number
}

export type RemediationBindingPatch = {
  enabled?: boolean
  actions?: RemediationActionSpec[]
  fix_script_id?: string | null
  fix_params_json?: Record<string, unknown>
  priority?: number
}

export type RemediationExecuteRequest = {
  incident_id?: string
  remediation_id: string
  device_id?: string
  resource_type?: string
  resource_id?: string
  note?: string
  params?: Record<string, unknown>
}

export type RemediationExecuteResponse = {
  remediation_run_id: string
  playbook_run_id: string
  status: string
  message: string
}

export type DashboardPulseBand = {
  key: string
  label: string
  current: number
  previous: number
  delta: number
  unit: string
  route: string
}

export type DashboardPulsePoint = {
  bucket: string
  runs_total: number
  runs_failed: number
  devices_seen: number
}

export type DashboardPulseResponse = {
  window: DashboardWindow
  generated_at: string
  bands: DashboardPulseBand[]
  points: DashboardPulsePoint[]
  response_items?: ResponseItemSummary[]
}

export type OperatorNotification = {
  notification_id: string
  event_type: string
  title: string
  message: string
  level: 'info' | 'success' | 'warning' | 'error'
  route?: string | null
  actor?: string | null
  created_at: string
  data: Record<string, unknown>
}

export type OperatorNotificationListResponse = {
  items: OperatorNotification[]
  limit: number
}

export type DeviceDebugResponse = {
  device: any
  assignments: any[]
  effective_policy: any
  device_capabilities: Record<string, unknown>
  unsupported_resource_types: string[]
  last_run?: any | null
  last_run_items: RunItemDetail[]
  active_response_items: ResponseItemSummary[]
  recent_response_timeline: ResponseTimelineEvent[]
}

export type RunItemDetail = {
  id: string
  ordinal: number
  resource_type: string
  resource_id: string
  name?: string | null
  compliant_before?: boolean | null
  compliant_after?: boolean | null
  changed: boolean
  reboot_required: boolean
  status_detect: string
  status_remediate: string
  status_validate: string
  started_at?: string | null
  ended_at?: string | null
  evidence?: Record<string, unknown>
  controls?: Array<{
    framework: string
    control_id: string
    title: string
    severity: 'critical' | 'high' | 'medium' | 'low' | string
    description?: string | null
    references?: string[]
    tags?: string[]
  }>
  error?: Record<string, unknown>
}

export type ComplianceControlSummary = {
  framework: string
  control_id: string
  title: string
  severity: 'critical' | 'high' | 'medium' | 'low' | string
  total_devices: number
  compliant: number
  noncompliant: number
  unknown: number
  exceptions: number
  last_evidence_at?: string | null
  closure_stage?: 'detected' | 'policy_mapped' | 'targeted' | 'enforced' | 'validated' | 'evidenced' | string
  closure_counts?: Record<string, number>
}

export type ComplianceDeviceControl = {
  framework: string
  control_id: string
  title?: string | null
  severity?: 'critical' | 'high' | 'medium' | 'low' | string | null
  status: 'compliant' | 'noncompliant' | 'unknown' | 'waived' | string
  last_evidence_at?: string | null
  evidence_id?: string | null
  closure_stage?: 'detected' | 'policy_mapped' | 'targeted' | 'enforced' | 'validated' | 'evidenced' | string
  closure_blockers?: string[]
}

export type ComplianceDeviceSummary = {
  device_id: string
  controls: ComplianceDeviceControl[]
}

export type ComplianceSnapshotResponse = {
  baseline_pack_id: string
  baseline_pack_version?: string | null
  as_of: string
  control_summary: ComplianceControlSummary[]
  device_summary: ComplianceDeviceSummary[]
  totals: {
    devices_scanned: number
    controls_scanned: number
  }
}

export type ComplianceException = {
  exception_id: string
  tenant_id: string
  baseline_pack_id: string
  framework: string
  control_id: string
  device_id?: string | null
  all_devices: boolean
  resource_type?: string | null
  resource_id?: string | null
  status: 'pending' | 'approved' | 'revoked' | string
  waiver_type: 'temporary' | 'indefinite' | string
  created_by: string
  approved_by?: string | null
  reason: string
  attachments: string[]
  created_at: string
  approved_at?: string | null
  expires_at?: string | null
  revoked_at?: string | null
}

export type ComplianceExceptionsListResponse = {
  items: ComplianceException[]
  total: number
  limit: number
  offset: number
}

export type ProofRecord = {
  proof_record_id: string
  source_run_id?: string | null
  source_run_item_id?: string | null
  device_id?: string | null
  device_key?: string | null
  hostname?: string | null
  baseline_pack_id?: string | null
  baseline_pack_name?: string | null
  policy_id?: string | null
  policy_name?: string | null
  framework: string
  control_id: string
  control_title?: string | null
  severity?: string | null
  resource_type: string
  resource_id: string
  status: 'noncompliant' | 'remediated' | 'validated_compliant' | string
  event_at: string
  exposure_window_id?: string | null
  exposure_window_status?: 'open' | 'remediated' | 'waived' | string | null
  exposure_duration_seconds?: number | null
  links?: Record<string, unknown>
  pre_state?: Record<string, unknown>
  post_state?: Record<string, unknown>
  remediation?: Record<string, unknown>
  validation?: Record<string, unknown>
  source_evidence?: Record<string, unknown>
}

export type ProofRecordListResponse = {
  items: ProofRecord[]
  total: number
  limit: number
  offset: number
  summary: Record<string, number>
}

export type ExposureWindow = {
  exposure_window_id: string
  device_id?: string | null
  device_key?: string | null
  hostname?: string | null
  baseline_pack_id?: string | null
  baseline_pack_name?: string | null
  framework: string
  control_id: string
  control_title?: string | null
  severity?: string | null
  resource_type: string
  resource_id: string
  status: 'open' | 'remediated' | 'waived' | string
  first_noncompliant_at: string
  last_noncompliant_at: string
  remediated_at?: string | null
  exposure_duration_seconds?: number | null
  latest_status?: string | null
  latest_proof_record_id?: string | null
  latest_run_id?: string | null
  links?: Record<string, unknown>
}

export type ExposureWindowListResponse = {
  items: ExposureWindow[]
  total: number
  limit: number
  offset: number
  summary: Record<string, number>
}

export type ComplianceExportJob = {
  export_id: string
  status: 'pending' | 'running' | 'completed' | 'failed' | string
  download_url?: string | null
  error?: string | null
}

export type ComplianceJob = {
  job_id: string
  tenant_id: string
  job_type: 'snapshot' | 'monthly_export' | string
  status: 'pending' | 'running' | 'completed' | 'failed' | string
  requested_by: string
  request_payload: Record<string, any>
  result_payload: Record<string, any>
  error?: string | null
  created_at: string
  started_at?: string | null
  completed_at?: string | null
}

export type ComplianceJobsListResponse = {
  items: ComplianceJob[]
  total: number
  limit: number
  offset: number
}

export type ComplianceReportScorecard = {
  baseline_pack_id: string
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  controls_total: number
  controls_compliant: number
  controls_noncompliant: number
  controls_unknown: number
  controls_waived: number
  control_pass_rate: number
  devices_total: number
  devices_compliant: number
  devices_at_risk: number
  devices_unknown: number
}

export type ComplianceReportTrendPoint = {
  date: string
  devices_compliant: number
  devices_noncompliant: number
  devices_unknown: number
  control_pass_rate: number
}

export type ComplianceReportDevicePostureTrend = {
  baseline_pack_id: string
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  points: ComplianceReportTrendPoint[]
}

export type ComplianceReportWaiverAgingControl = {
  framework: string
  control_id: string
  active: number
  expiring_7d: number
  expiring_30d: number
  expired_open: number
}

export type ComplianceReportWaiverAging = {
  baseline_pack_id: string
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  active_total: number
  expiring_7d: number
  expiring_30d: number
  expired_open: number
  buckets: { bucket: string; count: number }[]
  controls: ComplianceReportWaiverAgingControl[]
}

export type ComplianceReportExport = {
  export_id: string
  status: string
  download_url: string
  content_type?: string | null
  file_size_bytes?: number | null
  checksum_sha256?: string | null
  expires_at?: string | null
  filters_json?: Record<string, unknown>
}

export type ComplianceReportExportListItem = {
  export_id: string
  baseline_pack_id: string
  status: string
  include_exceptions: boolean
  requested_by: string
  created_at: string
  completed_at?: string | null
  download_url: string
  content_type?: string | null
  file_size_bytes?: number | null
  checksum_sha256?: string | null
  expires_at?: string | null
  filters_json?: Record<string, unknown>
}

export type ComplianceReportExportListResponse = {
  items: ComplianceReportExportListItem[]
  total: number
  limit: number
  offset: number
}

export type OpsSoftwareFailureReportItem = {
  resource_type: string
  resource_id: string
  failure_events: number
  affected_devices: number
  last_seen_at?: string | null
  top_error?: string | null
}

export type OpsSoftwareFailureReportResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  total: number
  items: OpsSoftwareFailureReportItem[]
}

export type OpsDriftHotspotReportItem = {
  resource_type: string
  resource_id: string
  drift_events: number
  affected_devices: number
  last_seen_at?: string | null
}

export type OpsDriftHotspotReportResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  total: number
  items: OpsDriftHotspotReportItem[]
}

export type OpsEndpointInstabilityReportItem = {
  device_id: string
  hostname?: string | null
  failed_runs: number
  drift_events: number
  remediation_failures: number
  instability_score: number
  last_seen_at?: string | null
}

export type OpsEndpointInstabilityReportResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  total: number
  items: OpsEndpointInstabilityReportItem[]
}

export type OpsSoftwareFailureErrorBucket = {
  error_signature: string
  count: number
}

export type OpsSoftwareFailureDetailItem = {
  run_id: string
  device_id: string
  hostname?: string | null
  resource_type: string
  resource_id: string
  failed_step: string
  error_signature: string
  started_at?: string | null
}

export type OpsSoftwareFailureDetailResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  resource_type: string
  resource_id: string
  total: number
  top_errors: OpsSoftwareFailureErrorBucket[]
  items: OpsSoftwareFailureDetailItem[]
}

export type OpsDriftTrendPoint = {
  date: string
  drift_events: number
  remediation_failures: number
  validation_failures: number
  affected_devices: number
}

export type OpsDriftTrendResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  resource_type: string
  resource_id: string
  points: OpsDriftTrendPoint[]
}

export type OpsEndpointInstabilityTimelinePoint = {
  period_start: string
  failed_runs: number
  drift_events: number
  remediation_failures: number
  instability_score: number
}

export type OpsEndpointInstabilityTimelineResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  bucket: 'day' | 'week' | string
  device_id: string
  hostname?: string | null
  points: OpsEndpointInstabilityTimelinePoint[]
}

export type InventoryCoverageDistributionItem = {
  key: string
  count: number
}

export type InventoryCoverageResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  managed_devices: number
  stale_devices: number
  external_device_assets: number
  unmanaged_estimate: number
  by_os: InventoryCoverageDistributionItem[]
  by_agent_version: InventoryCoverageDistributionItem[]
}

export type EndpointIssueItem = {
  device_id: string
  hostname?: string | null
  failed_runs: number
  drift_events: number
  remediation_failures: number
  issue_score: number
  last_seen_at?: string | null
}

export type EndpointIssueReportResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  total: number
  items: EndpointIssueItem[]
}

export type ReportsDashboardSummaryResponse = {
  generated_at: string
  data_as_of?: string | null
  freshness_state?: 'fresh' | 'stale' | 'building' | string
  snapshot_source?: 'precomputed' | 'cached' | 'live_fallback' | string | null
  window_days: number
  software_failures: OpsSoftwareFailureReportResponse
  drift_hotspots: OpsDriftHotspotReportResponse
  endpoint_instability: OpsEndpointInstabilityReportResponse
  inventory_coverage: InventoryCoverageResponse
  endpoints_with_issues: EndpointIssueReportResponse
  scorecard?: ComplianceReportScorecard | null
  device_posture_trend?: ComplianceReportDevicePostureTrend | null
  waiver_aging?: ComplianceReportWaiverAging | null
  latest_export?: ComplianceReportExportListItem | null
}

export type ReportPreset = {
  preset_id: string
  name: string
  report_slug: string
  filters_json: Record<string, unknown>
  is_default: boolean
  created_by: string
  updated_by: string
  created_at: string
  updated_at: string
}

export type ReportPresetListResponse = {
  items: ReportPreset[]
  total: number
}

export type RunLogEvent = {
  id: string
  ts: string
  level: 'debug' | 'info' | 'warning' | 'error' | string
  message: string
  data: Record<string, unknown>
  run_item_id?: string | null
}

export type PolicyOperationsRuleSummary = {
  id: string
  enabled: boolean
  actions: RemediationActionSpec[]
  fix_script_id?: string | null
  fix_params_json: Record<string, unknown>
  created_by?: string | null
  created_at: string
  updated_at: string
}

export type PolicyOperationsPlaybookSummary = {
  id: string
  remediation_run_id?: string | null
  status: string
  terminal_reason?: string | null
  human_action_required?: boolean
  human_action_hint?: string | null
  device_id: string
  device_name?: string | null
  created_at: string
  updated_at: string
  evidence_run_id?: string | null
  diagnostic_command_id?: string | null
}

export type PolicyOperationsResourceSummary = {
  resource_key: string
  resource_type: string
  resource_id: string
  display_name: string
  rule?: PolicyOperationsRuleSummary | null
  recent_runs_24h: number
  failed_runs_24h: number
  open_runs: number
  latest_playbook?: PolicyOperationsPlaybookSummary | null
}

export type PolicyOperationsSummaryResponse = {
  policy_id: string
  policy_name: string
  is_active: boolean
  heuristic_threshold_count: number
  heuristic_window_hours: number
  automation_suppressed: boolean
  suppression_reason?: string | null
  resources: PolicyOperationsResourceSummary[]
}

export type PolicyOperationsRuleUpsertRequest = {
  enabled: boolean
  actions?: RemediationActionSpec[]
  fix_script_id?: string | null
  fix_params_json?: Record<string, unknown>
}

export type RemediationPlaybookStepOut = {
  id: string
  step_ordinal: number
  step_type: string
  status: string
  command_id?: string | null
  run_id?: string | null
  started_at?: string | null
  ended_at?: string | null
  result_json?: Record<string, unknown>
  error_json?: Record<string, unknown>
}

export type RemediationPlaybookRunOut = {
  id: string
  tenant_id: string
  remediation_id?: string | null
  playbook_id?: string | null
  device_id: string
  resource_type: string
  resource_id: string
  trigger_run_id?: string | null
  trigger_reason: string
  status: string
  started_at?: string | null
  ended_at?: string | null
  evidence_run_id?: string | null
  diagnostic_command_id?: string | null
  diagnostic_meta_json?: Record<string, unknown>
  terminal_reason?: string | null
  human_action_required?: boolean
  human_action_hint?: string | null
  last_error?: string | null
  last_transition_at?: string | null
  created_at: string
  updated_at: string
  steps?: RemediationPlaybookStepOut[]
}

export type RunDetailResponse = {
  id: string
  device_id: string
  kind?: string | null
  correlation_id?: string | null
  started_at: string
  ended_at?: string | null
  status: string
  agent_version?: string | null
  summary: Record<string, unknown>
  policy_snapshot?: Record<string, unknown>
  validation_mode?: string | null
  drift_suspected?: boolean | null
  last_full_sweep_at?: string | null
  last_observed_state_hash?: string | null
  items: RunItemDetail[]
  logs: RunLogEvent[]
  items_total?: number
  logs_total?: number
  items_limit?: number
  logs_limit?: number
  items_truncated?: boolean
  logs_truncated?: boolean
  remediation_timeline?: Array<{
    id: string
    status: string
    trigger_reason?: string
    terminal_reason?: string | null
    human_action_required?: boolean
    human_action_hint?: string | null
    resource_type: string
    resource_id: string
    started_at?: string | null
    ended_at?: string | null
    evidence_run_id?: string | null
    diagnostic_command_id?: string | null
    diagnostic_meta?: Record<string, unknown>
    steps: Array<{
      id: string
      step_ordinal: number
      step_type: string
      status: string
      command_id?: string | null
      run_id?: string | null
      started_at?: string | null
      ended_at?: string | null
      result?: Record<string, unknown>
      error?: Record<string, unknown>
    }>
  }>
  automation_suppressed?: boolean
  proof_records?: ProofRecord[]
  proof_summary?: Record<string, unknown>
}

export type RunItemPageResponse = {
  items: RunItemDetail[]
  total: number
  limit: number
  offset: number
  truncated?: boolean
}

export type RunLogPageResponse = {
  items: RunLogEvent[]
  total: number
  limit: number
  offset: number
  truncated?: boolean
}

export type AuditEvent = {
  id: string
  ts: string
  actor_type: string
  actor_id: string
  action: string
  target_type?: string | null
  target_id?: string | null
  request_path?: string | null
  correlation_id?: string | null
  remote_addr?: string | null
  data: Record<string, unknown>
}

export type AuditListResponse = {
  items: AuditEvent[]
  limit: number
  next_cursor?: string
}

export type AuditListParams = {
  start_ts?: string
  end_ts?: string
  actor_type?: string
  actor_id?: string
  action?: string
  target_type?: string
  target_id?: string
  q?: string
  limit?: number
  cursor?: string
}

export type AuthDiscoverResponse = {
  mode: 'oidc' | 'choose_tenant' | 'password_disabled'
  tenant?: { id: string; name?: string | null }
  tenants?: { id: string; name?: string | null }[]
  issuer_url?: string | null
  client_id?: string | null
  login_url?: string | null
  error?: string | null
}

export const DEFAULT_DEVICE_LIMIT = 200

async function parseJsonSafe(resp: Response): Promise<any> {
  const text = await resp.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const s = loadSession()
  if (!s) throw new Error('Not logged in')

  const headers = new Headers(init?.headers || {})
  if (s.adminKey) headers.set('X-Admin-Key', s.adminKey)
  if (s.tenantId) headers.set('X-Tenant-ID', s.tenantId)
  headers.set('Accept', 'application/json')
  if (init?.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const url = s.apiBaseUrl.replace(/\/$/, '') + path
  const resp = await fetch(url, { ...init, headers, credentials: 'include' })

  if (!resp.ok) {
    if (resp.status === 401) {
      clearSession()
      if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
        window.location.assign('/login')
      }
    }
    const detail = await parseJsonSafe(resp)
    const err: ApiError = { status: resp.status, detail }
    throw err
  }

  return (await parseJsonSafe(resp)) as T
}

export async function authDiscover(
  identifier: string,
  baseUrl: string = apiBaseUrl()
): Promise<AuthDiscoverResponse> {
  const trimmedBase = baseUrl.replace(/\/$/, '')
  const resp = await fetch(`${trimmedBase}/api/v1/auth/discover`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ identifier }),
  })
  if (!resp.ok) {
    const detail = await parseJsonSafe(resp)
    const err: ApiError = { status: resp.status, detail }
    throw err
  }
  return (await parseJsonSafe(resp)) as AuthDiscoverResponse
}

function isOidcSession(): boolean {
  const session = loadSession()
  if (!session) return false
  if (session.adminKey) return false
  return session.authMode === 'oidc'
}

export async function fetchInstallerZip(path: string, payload: any = {}): Promise<Blob> {
  const s = loadSession()
  if (!s) throw new Error('Not logged in')

  const headers = new Headers()
  if (s.adminKey) headers.set('X-Admin-Key', s.adminKey)
  if (s.tenantId) headers.set('X-Tenant-ID', s.tenantId)
  headers.set('Accept', 'application/zip')
  headers.set('Content-Type', 'application/json')

  const url = s.apiBaseUrl.replace(/\/$/, '') + path
  const resp = await fetch(url, {
    method: 'POST',
    headers,
    body: JSON.stringify(payload || {}),
    credentials: 'include'
  })
  if (!resp.ok) {
    if (resp.status === 401) {
      clearSession()
      if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
        window.location.assign('/login')
      }
    }
    const detail = await parseJsonSafe(resp)
    const err: ApiError = { status: resp.status, detail }
    throw err
  }
  return resp.blob()
}

export async function apiFetchBlob(path: string): Promise<Blob> {
  const s = loadSession()
  if (!s) throw new Error('Not logged in')
  const headers = new Headers()
  if (s.adminKey) headers.set('X-Admin-Key', s.adminKey)
  if (s.tenantId) headers.set('X-Tenant-ID', s.tenantId)
  headers.set('Accept', 'application/zip')
  const url = s.apiBaseUrl.replace(/\/$/, '') + path
  const resp = await fetch(url, { method: 'GET', headers, credentials: 'include' })
  if (!resp.ok) {
    if (resp.status === 401) {
      clearSession()
      if (typeof window !== 'undefined' && window.location.pathname !== '/login') {
        window.location.assign('/login')
      }
    }
    const detail = await parseJsonSafe(resp)
    const err: ApiError = { status: resp.status, detail }
    throw err
  }
  return resp.blob()
}

export type SoftwareLibraryListItem = {
  // Legacy/list fields
  id: string
  name: string
  description?: string | null
  kind?: string
  sha256?: string
  sha256_detect?: string
  sha256_install?: string
  sha256_uninstall?: string
  updated_at?: string

  // Extended metadata (optional to preserve backward compatibility)
  scope?: string
  tenant_id?: string | null
  publisher?: string | null
  category?: string | null
  source_type?: string
  winget_id?: string | null
  winget_source?: string | null
  winget_version?: string | null
  pre_install_script_id?: string | null
  post_install_script_id?: string | null
  install_timeout_seconds?: number | null
  last_validated_at?: string | null
  last_validation_error?: string | null
  active?: boolean
  support_tier?: 'supported' | 'community' | 'local'
  deprecated?: boolean
  origin_item_id?: string | null
  origin_version_id?: string | null
  latest_published_version_id?: string | null
  latest_published_version?: SoftwareLibraryVersionSummary | null
  upstream_latest_version_id?: string | null
  upstream_has_updates?: boolean
  diverged_from_origin?: boolean
  definition_sha256?: string | null
  definition_json?: Record<string, unknown> | null
  created_at?: string
  created_by_actor_type?: string | null
  created_by_actor_id?: string | null
}

export type SoftwareLibraryItemDetail = SoftwareLibraryListItem & {
  description?: string | null
  ps_script?: string | null
  ps_uninstall_script?: string | null
  detect_script?: string | null
}



export type SoftwareLibraryVersionSummary = {
  id: string
  software_item_id: string
  status: 'draft' | 'published' | 'deprecated'
  schema_version: number
  definition_sha256: string
  message?: string | null
  created_at: string
  created_by?: string | null
}

export type SoftwareLibraryVersionDetail = SoftwareLibraryVersionSummary & {
  definition_json: Record<string, unknown>
}

export type SoftwareWhereUsedPolicyRef = {
  policy_id: string
  policy_name: string
  reference_type: string
  referenced_version_id?: string | null
}
// Backward-compatible alias for existing callers.
export type SoftwareLibraryItem = SoftwareLibraryListItem

// UI expects a discriminated scope type for global vs tenant.
export type SoftwareLibraryScope = 'global' | 'local' | 'tenant'

export type SoftwareLibraryItemRef = {
  id: string
  scope: SoftwareLibraryScope
  tenantId?: string
}

export type UpsertSoftwareLibraryItemRequest = {
  name: string
  description?: string | null
  source_type: 'powershell' | 'winget'
  detect_script?: string | null
  ps_script?: string | null
  ps_uninstall_script?: string | null
  winget_id?: string | null
  winget_source?: string | null
  winget_version?: string | null
  pre_install_script_id?: string | null
  post_install_script_id?: string | null
  install_timeout_seconds?: number | null
  active?: boolean
  // optional metadata (server supports these)
  publisher?: string | null
  category?: string | null
}

// -------------------------
// Script Library
// -------------------------

export type ScriptLanguage = 'powershell' | string
export type ScriptScope = 'local' | 'tenant' | 'global'
export type ScriptSupportTier = 'supported' | 'community' | 'local'
export type ScriptVersionStatus = 'draft' | 'published' | 'deprecated'

export type ScriptLibraryItemSummary = {
  id: string
  name: string
  description?: string | null
  language: ScriptLanguage
  sha256: string
  scope: ScriptScope
  support_tier: ScriptSupportTier
  tenant_id?: string | null
  active: boolean
  deprecated: boolean
  origin_item_id?: string | null
  origin_version_id?: string | null
  latest_published_version_id?: string | null
  latest_published_version?: ScriptLibraryVersionSummary | null
  upstream_latest_version_id?: string | null
  upstream_has_updates?: boolean
  diverged_from_origin?: boolean
  created_at: string
  updated_at: string
}

export type ScriptLibraryVersionSummary = {
  id: string
  script_item_id: string
  status: ScriptVersionStatus
  content_sha256: string
  message?: string | null
  created_at: string
  created_by?: string | null
}

export type ScriptLibraryVersionDetail = ScriptLibraryVersionSummary & {
  content: string
}

export type ScriptWhereUsedPolicyRef = {
  policy_id: string
  policy_name: string
  reference_type: string
  referenced_version_id?: string | null
}

// Alias used throughout the UI
export type ScriptLibraryListItem = ScriptLibraryItemSummary

export type ScriptLibraryItemDetail = ScriptLibraryItemSummary & {
  body: string
}

export type UpsertScriptLibraryItemRequest = {
  name: string
  description?: string | null
  language: ScriptLanguage
  body: string
  active?: boolean
  scope?: ScriptScope
  message?: string
}

export type CreateScriptVersionRequest = {
  content: string
  message?: string
}

export type CloneScriptRequest = {
  new_name?: string
  notes?: string
}

type ScriptLibraryListResponse = {
  items: ScriptLibraryItemSummary[]
  total: number
}

type ScriptLibraryItemsListResponse = ScriptLibraryListResponse

type ScriptLibraryBodyResponse = {
  body: string
  sha256: string
}

type ScriptLibraryItemResponse = {
  item: ScriptLibraryItemDetail
}

type ScriptLibraryVersionsListResponse = {
  items: ScriptLibraryVersionSummary[]
}

type ScriptLibraryVersionResponse = {
  version: ScriptLibraryVersionDetail
}

type ScriptVersionPublishResponse = {
  version: ScriptLibraryVersionSummary
  item: ScriptLibraryItemDetail
}

type ScriptWhereUsedResponse = {
  items: ScriptWhereUsedPolicyRef[]
}

type SoftwareLibraryListResponse = {
  items: SoftwareLibraryListItem[]
  total?: number
}

type SoftwareLibraryItemResponse = {
  item: SoftwareLibraryItemDetail
}
type SoftwareLibraryVersionsListResponse = {
  items: SoftwareLibraryVersionSummary[]
}

type SoftwareLibraryVersionResponse = {
  version: SoftwareLibraryVersionDetail
}

type SoftwareWhereUsedResponse = {
  items: SoftwareWhereUsedPolicyRef[]
}


const buildQueryString = (params: Record<string, any> = {}) => {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue
    qs.set(k, String(v))
  }
  const queryString = qs.toString()
  return queryString ? `?${queryString}` : ''
}

export function listRunsWithFilters(params: RunsListParams = {}): Promise<RunsListResponse> {
  return apiFetch<RunsListResponse>(`/api/v1/admin/runs${buildQueryString(params)}`)
}

export function getRunDetail(runId: string): Promise<RunDetailResponse> {
  if (!runId) throw new Error('runId is required')
  return apiFetch<RunDetailResponse>(`/api/v1/admin/runs/${runId}`)
}

export function listRunItems(
  runId: string,
  params: { limit?: number; offset?: number } = {}
): Promise<RunItemPageResponse> {
  if (!runId) throw new Error('runId is required')
  return apiFetch<RunItemPageResponse>(`/api/v1/admin/runs/${runId}/items${buildQueryString(params)}`)
}

export function listRunLogs(
  runId: string,
  params: { q?: string; level?: string; limit?: number; offset?: number } = {}
): Promise<RunLogPageResponse> {
  if (!runId) throw new Error('runId is required')
  return apiFetch<RunLogPageResponse>(`/api/v1/admin/runs/${runId}/logs${buildQueryString(params)}`)
}

export function listAuditEvents(params: AuditListParams = {}): Promise<AuditListResponse> {
  return apiFetch<AuditListResponse>(`/api/v1/admin/audit${buildQueryString(params)}`)
}

export async function fetchDevicesWithFallback(params: Record<string, any> = {}) {
  const limit = params.limit ?? DEFAULT_DEVICE_LIMIT
  const nextParams = { ...params, limit }

  try {
    return await apiFetch<any>(`/api/v1/admin/devices${buildQueryString({ ...nextParams, include_health: true })}`)
  } catch (err) {
    const apiErr = err as ApiError
    if (apiErr?.status !== 422) throw err
    console.error('Device list rejected include_health', err, apiErr?.detail)
    try {
      return await apiFetch<any>(`/api/v1/admin/devices${buildQueryString(nextParams)}`)
    } catch (retryErr) {
      const retryApiErr = retryErr as ApiError
      if (retryApiErr?.status !== 422) throw retryErr
      console.error('Device list rejected without health', retryErr, retryApiErr?.detail)
      if (limit > 50) {
        return apiFetch<any>(`/api/v1/admin/devices${buildQueryString({ ...nextParams, limit: 50 })}`)
      }
      throw retryErr
    }
  }
}

export async function fetchAllDevicesPaged(targetCount = 1000) {
  const pageSize = DEFAULT_DEVICE_LIMIT
  let offset = 0
  const items: any[] = []
  while (items.length < targetCount) {
    const resp = await fetchDevicesWithFallback({ limit: pageSize, offset })
    const pageItems = resp?.items || []
    items.push(...pageItems)
    if (pageItems.length < pageSize) break
    offset += pageSize
  }
  return items
}

// Convenience helpers
// -----------------------------
// Targeting (device groups / devices)
// -----------------------------

export type DeviceGroupListItem = {
  id: string;
  name: string;
  description?: string | null;
  query?: unknown;
  created_at?: string | null;
  updated_at?: string | null;
};

export type DeviceGroupsResponse = {
  device_groups: DeviceGroupListItem[];
};

export type GroupPolicyAssignment = {
  group_id: string;
  policy_id: string;
  policy_name?: string | null;
  priority: number;
  mode: string;
  active: boolean;
  created_at?: string | null;
  updated_at?: string | null;
};

export type DeviceGroupAssignmentsResponse = {
  group_id: string;
  assignments: GroupPolicyAssignment[];
};

export type DevicePolicyAssignment = {
  policy_id: string;
  policy_name?: string | null;
  priority: number;
  mode: string;
  is_active: boolean;
};

export type DeviceAssignmentsResponse = {
  device_id: string;
  assignments: DevicePolicyAssignment[];
};

export type PolicyAssignTargetRequest = {
  target_kind: "device" | "device_group";
  target_id: string;
  policy_id: string;
  priority: number;
  mode: string;
  active: boolean;
};

export const api = {
  authDiscover: (identifier: string, baseUrl?: string) => authDiscover(identifier, baseUrl),
  authWhoami: () => apiFetch<any>('/api/v1/auth/whoami'),
  authTenants: () =>
    apiFetch<{ memberships?: { tenant_id: string; tenant_name?: string | null }[] }>(
      '/api/v1/auth/tenants'
    ),
  setAuthTenant: (tenantId: string) =>
    apiFetch<any>('/api/v1/auth/tenant', {
      method: 'POST',
      body: JSON.stringify({ tenant_id: tenantId }),
    }),
  whoami: () =>
    isOidcSession() ? apiFetch<any>('/api/v1/auth/whoami') : apiFetch<any>('/api/v1/admin/whoami'),
  listTenants: () =>
    isOidcSession()
      ? apiFetch<{ memberships?: { tenant_id: string; tenant_name?: string | null }[] }>(
          '/api/v1/auth/tenants'
        ).catch((err: ApiError) => {
          if (err?.status !== 403 && err?.status !== 404) throw err
          return apiFetch<{ items?: TenantSummary[]; tenants?: TenantSummary[]; total?: number }>(
            '/api/v1/admin/tenants'
          )
        })
      : apiFetch<{ items?: TenantSummary[]; tenants?: TenantSummary[]; total?: number }>(
          '/api/v1/admin/tenants'
        ),
  createTenant: (name: string) =>
    apiFetch<any>('/api/v1/admin/tenants', {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  listDevices: (params: Record<string, any> = {}) => {
    return apiFetch<any>(`/api/v1/admin/devices${buildQueryString(params)}`)
  },
  revokeDeviceToken: (deviceId: string) => {
    if (!deviceId) throw new Error('deviceId is required')
    return apiFetch<any>(`/api/v1/admin/devices/${deviceId}/revoke-token`, { method: 'POST' })
  },
  deleteDevice: (deviceId: string) => {
    if (!deviceId) throw new Error('deviceId is required')
    return apiFetch<any>(`/api/v1/admin/devices/${deviceId}`, { method: 'DELETE' })
  },
  addDeviceGroupMembers: (tenantId: string, groupId: string, payload: { device_ids: string[] }) => {
    if (!tenantId) throw new Error('tenantId is required')
    if (!groupId) throw new Error('groupId is required')
    return apiFetch<any>(
      `/api/v1/admin/tenants/${tenantId}/device-groups/${groupId}/memberships`,
      { method: 'POST', body: JSON.stringify(payload) }
    )
  },
  listRuns: (params: RunsListParams = {}) => listRunsWithFilters(params),
  /**
   * @deprecated Use `listIncidentCenterIncidents`.
   */
  getDashboardTriage: (
    params: {
      window?: DashboardWindow
      status?: DashboardTriageStatus
      severity?: DashboardTriageSeverity
      assignee?: string
      limit?: number
      offset?: number
    } = {}
  ) =>
    apiFetch<DashboardTriageListResponse>(
      `/api/v1/admin/dashboard/triage${buildQueryString({
        window: params.window,
        status: params.status,
        severity: params.severity,
        assignee: params.assignee,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  /**
   * @deprecated Use `postIncidentCenterAction`.
   */
  updateDashboardTriageIncident: (incidentId: string, payload: DashboardTriagePatchRequest) =>
    apiFetch<DashboardTriageIncident>(`/api/v1/admin/dashboard/triage/${encodeURIComponent(incidentId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  getDashboardPulse: (params: { window?: DashboardWindow } = {}) =>
    apiFetch<DashboardPulseResponse>(
      `/api/v1/admin/dashboard/pulse${buildQueryString({ window: params.window })}`
    ),
  listOperatorNotifications: (params: { limit?: number } = {}) =>
    apiFetch<OperatorNotificationListResponse>(
      `/api/v1/admin/notifications${buildQueryString({ limit: params.limit })}`
    ),
  listIncidents: (
    params: {
      window?: DashboardWindow
      status?: IncidentWorkflowStatus
      severity?: IncidentSeverity
      assignee?: string
      silenced?: 'all' | 'yes' | 'no'
      search?: string
      sort?: 'priority_desc' | 'priority_asc' | 'event_desc' | 'event_asc'
      limit?: number
      offset?: number
    } = {}
  ) =>
    apiFetch<IncidentListResponse>(
      `/api/v1/admin/incidents${buildQueryString({
        window: params.window,
        status: params.status,
        severity: params.severity,
        assignee: params.assignee,
        silenced: params.silenced,
        search: params.search,
        sort: params.sort,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getIncidentSummary: (
    params: {
      window?: DashboardWindow
      status?: IncidentWorkflowStatus
      severity?: IncidentSeverity
      assignee?: string
      silenced?: 'all' | 'yes' | 'no'
      search?: string
      sort?: 'priority_desc' | 'priority_asc' | 'event_desc' | 'event_asc'
    } = {}
  ) =>
    apiFetch<IncidentSummaryResponse>(
      `/api/v1/admin/incidents/summary${buildQueryString({
        window: params.window,
        status: params.status,
        severity: params.severity,
        assignee: params.assignee,
        silenced: params.silenced,
        search: params.search,
        sort: params.sort,
      })}`
    ),
  getIncident: (incidentId: string, params: { window?: DashboardWindow } = {}) =>
    apiFetch<IncidentItem>(
      `/api/v1/admin/incidents/${encodeURIComponent(incidentId)}${buildQueryString({ window: params.window })}`
    ),
  updateIncident: (incidentId: string, payload: IncidentPatchRequest, params: { window?: DashboardWindow } = {}) =>
    apiFetch<IncidentItem>(
      `/api/v1/admin/incidents/${encodeURIComponent(incidentId)}${buildQueryString({ window: params.window })}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    ),
  listIncidentCenterIncidents: (
    params: {
      window?: DashboardWindow
      status?: IncidentCenterFilterStatus
      severity?: IncidentSeverity
      assignee?: string
      silenced?: 'all' | 'yes' | 'no'
      search?: string
      sort?: 'priority_desc' | 'priority_asc' | 'event_desc' | 'event_asc'
      limit?: number
      offset?: number
    } = {}
  ) =>
    apiFetch<IncidentCenterIncidentListResponse>(
      `/api/v1/admin/incident-center/incidents${buildQueryString({
        window: params.window,
        status: params.status,
        severity: params.severity,
        assignee: params.assignee,
        silenced: params.silenced,
        search: params.search,
        sort: params.sort,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getIncidentCenterIncident: (incidentId: string, params: { window?: DashboardWindow } = {}) =>
    apiFetch<IncidentCenterIncidentDetailResponse>(
      `/api/v1/admin/incident-center/incidents/${encodeURIComponent(incidentId)}${buildQueryString({
        window: params.window,
      })}`
    ),
  postIncidentCenterAction: (
    incidentId: string,
    payload: IncidentCenterActionRequest,
    params: { window?: DashboardWindow } = {}
  ) =>
    apiFetch<IncidentCenterActionResponse>(
      `/api/v1/admin/incident-center/incidents/${encodeURIComponent(incidentId)}/actions${buildQueryString({
        window: params.window,
      })}`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  getIncidentCenterTimeline: (incidentId: string, params: { window?: DashboardWindow } = {}) =>
    apiFetch<IncidentCenterTimelineResponse>(
      `/api/v1/admin/incident-center/incidents/${encodeURIComponent(incidentId)}/timeline${buildQueryString({
        window: params.window,
      })}`
    ),
  getIncidentCenterActionQueue: (params: { limit?: number } = {}) =>
    apiFetch<IncidentCenterActionQueueResponse>(
      `/api/v1/admin/incident-center/action-queue${buildQueryString(params)}`
    ),
  approveIncidentCenterQueueItem: (
    queueItemId: string,
    payload: IncidentCenterQueueDecisionRequest = {}
  ) =>
    apiFetch<IncidentCenterQueueDecisionResponse>(
      `/api/v1/admin/incident-center/action-queue/${encodeURIComponent(queueItemId)}/approve`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  rejectIncidentCenterQueueItem: (
    queueItemId: string,
    payload: IncidentCenterQueueDecisionRequest = {}
  ) =>
    apiFetch<IncidentCenterQueueDecisionResponse>(
      `/api/v1/admin/incident-center/action-queue/${encodeURIComponent(queueItemId)}/reject`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  dismissIncidentCenterQueueItem: (
    queueItemId: string,
    payload: IncidentCenterQueueDecisionRequest = {}
  ) =>
    apiFetch<IncidentCenterQueueDecisionResponse>(
      `/api/v1/admin/incident-center/action-queue/${encodeURIComponent(queueItemId)}/dismiss`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  listRemediationCatalog: (params: { q?: string; enabled?: boolean } = {}) =>
    apiFetch<RemediationCatalogListResponse>(
      `/api/v1/admin/remediation/catalog${buildQueryString(params)}`
    ),
  createRemediationCatalogItem: (payload: RemediationCatalogCreate) =>
    apiFetch<RemediationCatalogItem>(`/api/v1/admin/remediation/catalog`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  patchRemediationCatalogItem: (remediationId: string, payload: RemediationCatalogPatch) =>
    apiFetch<RemediationCatalogItem>(
      `/api/v1/admin/remediation/catalog/${encodeURIComponent(remediationId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }
    ),
  cloneRemediationCatalogItem: (remediationId: string) =>
    apiFetch<RemediationCatalogItem>(
      `/api/v1/admin/remediation/catalog/${encodeURIComponent(remediationId)}/clone-template`,
      {
        method: 'POST',
      }
    ),
  listRemediationBindings: () =>
    apiFetch<RemediationBindingListResponse>(`/api/v1/admin/remediation/bindings`),
  upsertRemediationBinding: (bindingId: string, payload: RemediationBindingPatch) =>
    apiFetch<RemediationBinding>(
      `/api/v1/admin/remediation/bindings/${encodeURIComponent(bindingId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(payload),
      }
    ),
  executeRemediation: (payload: RemediationExecuteRequest, params: { window?: DashboardWindow } = {}) =>
    apiFetch<RemediationExecuteResponse>(
      `/api/v1/admin/remediation/execute${buildQueryString({ window: params.window })}`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),
  getRunDetail: (runId: string) => getRunDetail(runId),
  listRunItems: (runId: string, params: { limit?: number; offset?: number } = {}) =>
    listRunItems(runId, params),
  listRunLogs: (
    runId: string,
    params: { q?: string; level?: string; limit?: number; offset?: number } = {}
  ) => listRunLogs(runId, params),
  searchAdmin: (q: string) =>
    apiFetch<any>(`/api/v1/admin/search${buildQueryString({ q })}`),
  deviceDebug: (deviceId: string) =>
    apiFetch<DeviceDebugResponse>(`/api/v1/admin/devices/${deviceId}/debug`),
  listPolicies: (params: Record<string, any> = {}) => {
    return apiFetch<any>(`/api/v1/admin/policies${buildQueryString(params)}`)
  },
  getComplianceSnapshot: (
    tenantId: string,
    baselinePackId: string,
    params: Record<string, any> = {}
  ) =>
    apiFetch<ComplianceSnapshotResponse>(
      `/api/v1/tenants/${tenantId}/baseline-packs/${baselinePackId}/compliance-snapshot${buildQueryString(params)}`
    ),
  listComplianceExceptions: (
    tenantId: string,
    baselinePackId: string,
    params: Record<string, any> = {}
  ) =>
    apiFetch<ComplianceExceptionsListResponse>(
      `/api/v1/tenants/${tenantId}/baseline-packs/${baselinePackId}/exceptions${buildQueryString(params)}`
    ),
  createComplianceException: (
    tenantId: string,
    baselinePackId: string,
    payload: Record<string, any>
  ) =>
    apiFetch<ComplianceException>(
      `/api/v1/tenants/${tenantId}/baseline-packs/${baselinePackId}/exceptions`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  approveComplianceException: (tenantId: string, baselinePackId: string, exceptionId: string) =>
    apiFetch<ComplianceException>(
      `/api/v1/tenants/${tenantId}/baseline-packs/${baselinePackId}/exceptions/${exceptionId}/approve`,
      { method: 'POST' }
    ),
  revokeComplianceException: (tenantId: string, baselinePackId: string, exceptionId: string) =>
    apiFetch<ComplianceException>(
      `/api/v1/tenants/${tenantId}/baseline-packs/${baselinePackId}/exceptions/${exceptionId}/revoke`,
      { method: 'POST' }
    ),
  createComplianceExport: (
    tenantId: string,
    baselinePackId: string,
    payload: { month: string; include_exceptions?: boolean }
  ) =>
    apiFetch<ComplianceExportJob>(
      `/api/v1/tenants/${tenantId}/baseline-packs/${baselinePackId}/exports`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  createComplianceSnapshotJob: (
    tenantId: string,
    payload: {
      baseline_pack_id: string
      as_of?: string
      framework?: string
      severity?: string
      include_exceptions?: boolean
      device_group?: string
      device_ids?: string[]
      level?: 'control' | 'device' | 'both'
      page?: number
      per_page?: number
    }
  ) =>
    apiFetch<ComplianceJob>(`/api/v1/tenants/${tenantId}/compliance/jobs/snapshot`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  createComplianceMonthlyExportJob: (
    tenantId: string,
    payload: {
      baseline_pack_id: string
      month: string
      include_exceptions?: boolean
    }
  ) =>
    apiFetch<ComplianceJob>(`/api/v1/tenants/${tenantId}/compliance/jobs/monthly-export`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listComplianceJobs: (
    tenantId: string,
    params: Record<string, any> = {}
  ) =>
    apiFetch<ComplianceJobsListResponse>(
      `/api/v1/tenants/${tenantId}/compliance/jobs${buildQueryString(params)}`
    ),
  getComplianceJob: (tenantId: string, jobId: string) =>
    apiFetch<ComplianceJob>(`/api/v1/tenants/${tenantId}/compliance/jobs/${jobId}`),
  retryComplianceJob: (tenantId: string, jobId: string) =>
    apiFetch<ComplianceJob>(`/api/v1/tenants/${tenantId}/compliance/jobs/${jobId}/retry`, {
      method: 'POST',
    }),
  getComplianceExport: (exportId: string) =>
    apiFetch<ComplianceExportJob>(`/api/v1/exports/${exportId}`),
  downloadComplianceExport: (exportId: string) => apiFetchBlob(`/api/v1/exports/${exportId}/download`),
  getComplianceReportScorecard: (
    tenantId: string,
    baselinePackId: string,
    params: { framework?: string; severity?: string; include_exceptions?: boolean } = {}
  ) =>
    apiFetch<ComplianceReportScorecard>(
      `/api/v1/tenants/${tenantId}/reports/compliance/scorecard${buildQueryString({
        baseline_pack_id: baselinePackId,
        framework: params.framework,
        severity: params.severity,
        include_exceptions: params.include_exceptions,
      })}`
    ),
  getComplianceReportDevicePostureTrend: (
    tenantId: string,
    baselinePackId: string,
    params: {
      window_days?: number
      framework?: string
      severity?: string
      include_exceptions?: boolean
    } = {}
  ) =>
    apiFetch<ComplianceReportDevicePostureTrend>(
      `/api/v1/tenants/${tenantId}/reports/compliance/device-posture-trend${buildQueryString({
        baseline_pack_id: baselinePackId,
        window_days: params.window_days,
        framework: params.framework,
        severity: params.severity,
        include_exceptions: params.include_exceptions,
      })}`
    ),
  getComplianceReportWaiverAging: (tenantId: string, baselinePackId: string) =>
    apiFetch<ComplianceReportWaiverAging>(
      `/api/v1/tenants/${tenantId}/reports/compliance/waiver-aging${buildQueryString({
        baseline_pack_id: baselinePackId,
      })}`
    ),
  getReportsDashboardSummary: (
    tenantId: string,
    params: {
      baseline_pack_id?: string
      window_days?: number
      framework?: string
      severity?: string
      include_exceptions?: boolean
    } = {}
  ) =>
    apiFetch<ReportsDashboardSummaryResponse>(
      `/api/v1/tenants/${tenantId}/reports/summary${buildQueryString({
        baseline_pack_id: params.baseline_pack_id,
        window_days: params.window_days,
        framework: params.framework,
        severity: params.severity,
        include_exceptions: params.include_exceptions,
      })}`
    ),
  getOpsSoftwareFailuresReport: (
    tenantId: string,
    params: { window_days?: number; limit?: number; offset?: number } = {}
  ) =>
    apiFetch<OpsSoftwareFailureReportResponse>(
      `/api/v1/tenants/${tenantId}/reports/ops/software-failures${buildQueryString({
        window_days: params.window_days,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getOpsSoftwareFailureDetailsReport: (
    tenantId: string,
    params: {
      resource_type: string
      resource_id: string
      window_days?: number
      limit?: number
      offset?: number
    }
  ) =>
    apiFetch<OpsSoftwareFailureDetailResponse>(
      `/api/v1/tenants/${tenantId}/reports/ops/software-failures/details${buildQueryString({
        resource_type: params.resource_type,
        resource_id: params.resource_id,
        window_days: params.window_days,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getOpsDriftHotspotsReport: (
    tenantId: string,
    params: { window_days?: number; limit?: number; offset?: number } = {}
  ) =>
    apiFetch<OpsDriftHotspotReportResponse>(
      `/api/v1/tenants/${tenantId}/reports/ops/drift-hotspots${buildQueryString({
        window_days: params.window_days,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getOpsDriftHotspotTrendReport: (
    tenantId: string,
    params: { resource_type: string; resource_id: string; window_days?: number }
  ) =>
    apiFetch<OpsDriftTrendResponse>(
      `/api/v1/tenants/${tenantId}/reports/ops/drift-hotspots/trend${buildQueryString({
        resource_type: params.resource_type,
        resource_id: params.resource_id,
        window_days: params.window_days,
      })}`
    ),
  getOpsEndpointInstabilityReport: (
    tenantId: string,
    params: { window_days?: number; limit?: number; offset?: number } = {}
  ) =>
    apiFetch<OpsEndpointInstabilityReportResponse>(
      `/api/v1/tenants/${tenantId}/reports/ops/endpoint-instability${buildQueryString({
        window_days: params.window_days,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getOpsEndpointInstabilityTimelineReport: (
    tenantId: string,
    params: { device_id: string; window_days?: number; bucket?: 'day' | 'week' }
  ) =>
    apiFetch<OpsEndpointInstabilityTimelineResponse>(
      `/api/v1/tenants/${tenantId}/reports/ops/endpoint-instability/timeline${buildQueryString({
        device_id: params.device_id,
        window_days: params.window_days,
        bucket: params.bucket,
      })}`
    ),
  getInventoryCoverageReport: (tenantId: string, params: { window_days?: number } = {}) =>
    apiFetch<InventoryCoverageResponse>(
      `/api/v1/tenants/${tenantId}/reports/inventory/coverage${buildQueryString({
        window_days: params.window_days,
      })}`
    ),
  getEndpointsWithIssuesReport: (
    tenantId: string,
    params: { window_days?: number; limit?: number; offset?: number } = {}
  ) =>
    apiFetch<EndpointIssueReportResponse>(
      `/api/v1/tenants/${tenantId}/reports/inventory/endpoints-with-issues${buildQueryString({
        window_days: params.window_days,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  listReportPresets: (tenantId: string) =>
    apiFetch<ReportPresetListResponse>(`/api/v1/tenants/${tenantId}/reports/presets`),
  createReportPreset: (
    tenantId: string,
    payload: {
      name: string
      report_slug: string
      filters_json?: Record<string, unknown>
      is_default?: boolean
    }
  ) =>
    apiFetch<ReportPreset>(`/api/v1/tenants/${tenantId}/reports/presets`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateReportPreset: (
    tenantId: string,
    presetId: string,
    payload: {
      name?: string
      report_slug?: string
      filters_json?: Record<string, unknown>
      is_default?: boolean
    }
  ) =>
    apiFetch<ReportPreset>(`/api/v1/tenants/${tenantId}/reports/presets/${presetId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteReportPreset: (tenantId: string, presetId: string) =>
    apiFetch<void>(`/api/v1/tenants/${tenantId}/reports/presets/${presetId}`, {
      method: 'DELETE',
    }),
  createComplianceReportExport: (
    tenantId: string,
    payload: {
      baseline_pack_id: string
      window_days?: number
      report_slug?: string
      framework?: string
      severity?: string
      include_exceptions?: boolean
      filters_json?: Record<string, unknown>
    }
  ) =>
    apiFetch<ComplianceReportExport>(
      `/api/v1/tenants/${tenantId}/reports/compliance/exports`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  listComplianceReportExports: (
    tenantId: string,
    params: { baseline_pack_id?: string; limit?: number; offset?: number } = {}
  ) =>
    apiFetch<ComplianceReportExportListResponse>(
      `/api/v1/tenants/${tenantId}/reports/compliance/exports${buildQueryString({
        baseline_pack_id: params.baseline_pack_id,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getComplianceReportExport: (tenantId: string, exportId: string) =>
    apiFetch<ComplianceReportExport>(
      `/api/v1/tenants/${tenantId}/reports/compliance/exports/${exportId}`
    ),
  getComplianceReportExportDownloadPath: (tenantId: string, exportId: string) =>
    `/api/v1/tenants/${tenantId}/reports/compliance/exports/${exportId}/download`,
  downloadComplianceReportExport: (tenantId: string, exportId: string) =>
    apiFetchBlob(`/api/v1/tenants/${tenantId}/reports/compliance/exports/${exportId}/download`),
  listProofRecords: (
    tenantId: string,
    params: {
      baseline_pack_id?: string
      framework?: string
      device_id?: string
      status?: string
      start_date?: string
      end_date?: string
      limit?: number
      offset?: number
    } = {}
  ) =>
    apiFetch<ProofRecordListResponse>(
      `/api/v1/tenants/${tenantId}/proof-of-control/records${buildQueryString({
        baseline_pack_id: params.baseline_pack_id,
        framework: params.framework,
        device_id: params.device_id,
        status: params.status,
        start_date: params.start_date,
        end_date: params.end_date,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  listProofExposureWindows: (
    tenantId: string,
    params: {
      baseline_pack_id?: string
      framework?: string
      device_id?: string
      status?: string
      start_date?: string
      end_date?: string
      limit?: number
      offset?: number
    } = {}
  ) =>
    apiFetch<ExposureWindowListResponse>(
      `/api/v1/tenants/${tenantId}/proof-of-control/windows${buildQueryString({
        baseline_pack_id: params.baseline_pack_id,
        framework: params.framework,
        device_id: params.device_id,
        status: params.status,
        start_date: params.start_date,
        end_date: params.end_date,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getProofRecord: (tenantId: string, proofRecordId: string) =>
    apiFetch<ProofRecord>(`/api/v1/tenants/${tenantId}/proof-of-control/records/${proofRecordId}`),
  createProofExport: (
    tenantId: string,
    payload: {
      baseline_pack_id: string
      start_date: string
      end_date: string
      framework?: string
      device_id?: string
      status?: string
    }
  ) =>
    apiFetch<ComplianceReportExport>(
      `/api/v1/tenants/${tenantId}/proof-of-control/exports`,
      { method: 'POST', body: JSON.stringify(payload) }
    ),
  listProofExports: (
    tenantId: string,
    params: { baseline_pack_id?: string; limit?: number; offset?: number } = {}
  ) =>
    apiFetch<ComplianceReportExportListResponse>(
      `/api/v1/tenants/${tenantId}/proof-of-control/exports${buildQueryString({
        baseline_pack_id: params.baseline_pack_id,
        limit: params.limit,
        offset: params.offset,
      })}`
    ),
  getProofExport: (tenantId: string, exportId: string) =>
    apiFetch<ComplianceReportExport>(
      `/api/v1/tenants/${tenantId}/proof-of-control/exports/${exportId}`
    ),
  getProofExportDownloadPath: (tenantId: string, exportId: string) =>
    `/api/v1/tenants/${tenantId}/proof-of-control/exports/${exportId}/download`,
  downloadProofExport: (tenantId: string, exportId: string) =>
    apiFetchBlob(`/api/v1/tenants/${tenantId}/proof-of-control/exports/${exportId}/download`),
  getPolicy: (policyId: string) => apiFetch<any>(`/api/v1/admin/policies/${policyId}`),
  deletePolicy: (policyId: string) =>
    apiFetch<void>(`/api/v1/admin/policies/${policyId}`, { method: 'DELETE' }),
  bulkPolicyAction: (payload: PolicyBulkActionRequest) =>
    apiFetch<PolicyBulkActionResponse>('/api/v1/admin/policies/bulk-action', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  upsertPolicy: (payload: any) =>
    apiFetch<any>('/api/v1/admin/policies', { method: 'POST', body: JSON.stringify(payload) }),
  getPolicyOperations: (policyId: string) =>
    apiFetch<PolicyOperationsSummaryResponse>(`/api/v1/admin/policies/${policyId}/operations`),
  upsertPolicyOperationsRule: (
    policyId: string,
    resourceKey: string,
    payload: PolicyOperationsRuleUpsertRequest
  ) =>
    apiFetch<PolicyOperationsRuleSummary>(
      `/api/v1/admin/policies/${policyId}/operations/resources/${encodeURIComponent(resourceKey)}/rule`,
      { method: 'PUT', body: JSON.stringify(payload) }
    ),
  listRemediationPlaybookRuns: (params: {
    device_id?: string
    resource_type?: string
    resource_id?: string
    status?: string
    trigger_run_id?: string
    limit?: number
    offset?: number
  } = {}) =>
    apiFetch<RemediationPlaybookRunOut[]>(
      `/api/v1/admin/remediation/playbooks/runs${buildQueryString(params)}`
    ),
  resumeRemediationPlaybookRun: (playbookRunId: string) =>
    apiFetch<RemediationPlaybookRunOut>(
      `/api/v1/admin/remediation/playbooks/runs/${playbookRunId}/resume`,
      { method: 'POST' }
    ),
  cancelRemediationPlaybookRun: (playbookRunId: string) =>
    apiFetch<RemediationPlaybookRunOut>(
      `/api/v1/admin/remediation/playbooks/runs/${playbookRunId}/cancel`,
      { method: 'POST' }
    ),
  retryRemediationPlaybookRun: (playbookRunId: string) =>
    apiFetch<RemediationPlaybookRunOut>(
      `/api/v1/admin/remediation/playbooks/runs/${playbookRunId}/retry`,
      { method: 'POST' }
    ),

  // -----------------------------
  // Targeting (device groups / devices)
  // -----------------------------
  listDeviceGroups: (tenantId: string, params: Record<string, any> = {}) => {
    if (!tenantId) throw new Error('tenantId is required')
    return apiFetch<DeviceGroupsResponse>(
      `/api/v1/admin/tenants/${tenantId}/device-groups${buildQueryString(params)}`
    )
  },

  listDeviceGroupAssignments: (tenantId: string, groupId: string) => {
    if (!tenantId) throw new Error('tenantId is required')
    if (!groupId) throw new Error('groupId is required')
    return apiFetch<DeviceGroupAssignmentsResponse>(
      `/api/v1/admin/tenants/${tenantId}/device-groups/${groupId}/assignments`
    )
  },

  listDeviceGroupMemberships: (tenantId: string, groupId: string, params: Record<string, any> = {}) => {
    if (!tenantId) throw new Error('tenantId is required')
    if (!groupId) throw new Error('groupId is required')
    return apiFetch<any>(
      `/api/v1/admin/tenants/${tenantId}/device-groups/${groupId}/memberships${buildQueryString(params)}`
    )
  },

  upsertDeviceGroupAssignment: (tenantId: string, groupId: string, payload: any) => {
    if (!tenantId) throw new Error('tenantId is required')
    if (!groupId) throw new Error('groupId is required')
    return apiFetch<GroupPolicyAssignment>(
      `/api/v1/admin/tenants/${tenantId}/device-groups/${groupId}/assignments`,
      { method: 'POST', body: JSON.stringify(payload) }
    )
  },

  deleteDeviceGroupAssignment: (tenantId: string, groupId: string, policyId: string) => {
    if (!tenantId) throw new Error('tenantId is required')
    if (!groupId) throw new Error('groupId is required')
    if (!policyId) throw new Error('policyId is required')
    return apiFetch<any>(
      `/api/v1/admin/tenants/${tenantId}/device-groups/${groupId}/assignments/${policyId}`,
      { method: 'DELETE' }
    )
  },

  listDeviceAssignments: (deviceId: string) => {
    if (!deviceId) throw new Error('deviceId is required')
    return apiFetch<DeviceAssignmentsResponse>(`/api/v1/admin/devices/${deviceId}/assignments`)
  },

  deleteDeviceAssignment: (deviceId: string, policyId: string) => {
    if (!deviceId) throw new Error('deviceId is required')
    if (!policyId) throw new Error('policyId is required')
    return apiFetch<any>(`/api/v1/admin/devices/${deviceId}/assignments/${policyId}`, {
      method: 'DELETE',
    })
  },

  generateAgentInstaller: (tenantId: string, payload: any = {}) => {
    if (!tenantId) throw new Error('tenantId is required')
    return fetchInstallerZip(`/api/v1/admin/tenants/${tenantId}/agent-installer`, payload)
  },

  assignPolicyTarget: (payload: PolicyAssignTargetRequest) => {
    const body = JSON.stringify(payload)
    return apiFetch<any>('/api/v1/admin/assign-policy-target', { method: 'POST', body }).catch(
      (err: ApiError) => {
        if (err?.status !== 404) throw err
        return apiFetch<any>('/api/v1/assign-policy-target', { method: 'POST', body })
      }
    )
  },


  listGlobalSoftwareLibrary: (params: Record<string, any> = {}) => {
    const s = loadSession()
    // Prefer tenant-scoped "global visible to tenant" endpoint when tenantId is present.
    if (s?.tenantId) {
      return apiFetch<SoftwareLibraryListResponse>(
        `/api/v1/admin/tenants/${s.tenantId}/software-library/global${buildQueryString(params)}`
      )
    }
    // Fallback for superadmin/no-tenant flows: list global-scoped items.
    return apiFetch<SoftwareLibraryListResponse>(
      `/api/v1/admin/software-library/items${buildQueryString(params)}`
    )
  },

  // NOTE: UI passes tenantId in params; support both explicit param and session tenantId.
  listTenantSoftwareLibrary: (params: Record<string, any> = {}) => {
    const s = loadSession()
    const { tenantId, ...rest } = params as any
    const tid = (tenantId as string | undefined) ?? s?.tenantId
    if (!tid) throw new Error('Tenant ID required for tenant software library')
    return apiFetch<SoftwareLibraryListResponse>(
      `/api/v1/admin/tenants/${tid}/software-library/items${buildQueryString(rest)}`
    )
  },

  // Back-compat: supports both:
  //   getSoftwareLibraryItem("id", "tenant" | "global")
  //   getSoftwareLibraryItem({ id, scope, tenantId })
  getSoftwareLibraryItem: (arg: string | SoftwareLibraryItemRef, scope?: SoftwareLibraryScope) => {
    const s = loadSession()
    const ref: SoftwareLibraryItemRef =
      typeof arg === 'string'
        ? { id: arg, scope: scope ?? 'global', tenantId: s?.tenantId ?? undefined }
        : arg

    if (ref.scope !== 'global') {
      const tid = ref.tenantId ?? s?.tenantId
      if (!tid) throw new Error('Tenant ID required for tenant software library item')
      return apiFetch<SoftwareLibraryItemResponse>(
        `/api/v1/admin/tenants/${tid}/software-library/items/${ref.id}`
      )
    }

    return apiFetch<SoftwareLibraryItemResponse>(`/api/v1/admin/software-library/items/${ref.id}`)
  },

  // UI-friendly wrappers (SoftwareLibraryPage / EditorModal)
  createSoftwareLibraryItem: (args: { scope: SoftwareLibraryScope; tenantId?: string; body: Record<string, any> }) => {
    const s = loadSession()
    if (args.scope !== 'global') {
      const tid = args.tenantId ?? s?.tenantId
      if (!tid) throw new Error('Tenant ID required for tenant software library item')
      return apiFetch<SoftwareLibraryItemResponse>(
        `/api/v1/admin/tenants/${tid}/software-library/items`,
        { method: 'POST', body: JSON.stringify(args.body) }
      )
    }
    return apiFetch<SoftwareLibraryItemResponse>(
      '/api/v1/admin/software-library/items',
      { method: 'POST', body: JSON.stringify(args.body) }
    )
  },

  updateSoftwareLibraryItem: (args: { id: string; scope: SoftwareLibraryScope; tenantId?: string; body: Record<string, any> }) => {
    const s = loadSession()
    if (!args.id) throw new Error('Item ID required')
    if (args.scope !== 'global') {
      const tid = args.tenantId ?? s?.tenantId
      if (!tid) throw new Error('Tenant ID required for tenant software library item')
      return apiFetch<SoftwareLibraryItemResponse>(
        `/api/v1/admin/tenants/${tid}/software-library/items/${args.id}`,
        { method: 'PUT', body: JSON.stringify(args.body) }
      )
    }
    return apiFetch<SoftwareLibraryItemResponse>(
      `/api/v1/admin/software-library/items/${args.id}`,
      { method: 'PUT', body: JSON.stringify(args.body) }
    )
  },

  deleteSoftwareLibraryItem: (args: { id: string; scope: SoftwareLibraryScope; tenantId?: string }) => {
    const s = loadSession()
    if (!args.id) throw new Error('Item ID required')
    if (args.scope !== 'global') {
      const tid = args.tenantId ?? s?.tenantId
      if (!tid) throw new Error('Tenant ID required for tenant software library item')
      return apiFetch<void>(
        `/api/v1/admin/tenants/${tid}/software-library/items/${args.id}`,
        { method: 'DELETE' }
      )
    }
    return apiFetch<void>(
      `/api/v1/admin/software-library/items/${args.id}`,
      { method: 'DELETE' }
    )
  },

  // Admin-only explicit endpoints (kept for existing callers)
  listAdminGlobalSoftwareLibrary: (params: Record<string, any> = {}) =>
    apiFetch<SoftwareLibraryListResponse>(
      `/api/v1/admin/software-library/items${buildQueryString(params)}`
    ),
  listAdminTenantSoftwareLibrary: (tenantId: string, params: Record<string, any> = {}) =>
    apiFetch<SoftwareLibraryListResponse>(
      `/api/v1/admin/tenants/${tenantId}/software-library/items${buildQueryString(params)}`
    ),
  getAdminGlobalSoftwareLibraryItem: (itemId: string) =>
    apiFetch<SoftwareLibraryItemResponse>(`/api/v1/admin/software-library/items/${itemId}`),
  getAdminTenantSoftwareLibraryItem: (tenantId: string, itemId: string) =>
    apiFetch<SoftwareLibraryItemResponse>(
      `/api/v1/admin/tenants/${tenantId}/software-library/items/${itemId}`
    ),
  createAdminGlobalSoftwareLibraryItem: (payload: UpsertSoftwareLibraryItemRequest) =>
    apiFetch<SoftwareLibraryItemResponse>('/api/v1/admin/software-library/items', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  createAdminTenantSoftwareLibraryItem: (
    tenantId: string,
    payload: UpsertSoftwareLibraryItemRequest
  ) =>
    apiFetch<SoftwareLibraryItemResponse>(
      `/api/v1/admin/tenants/${tenantId}/software-library/items`,
      {
        method: 'POST',
        body: JSON.stringify(payload)
      }
    ),
  updateAdminGlobalSoftwareLibraryItem: (itemId: string, payload: UpsertSoftwareLibraryItemRequest) =>
    apiFetch<SoftwareLibraryItemResponse>(`/api/v1/admin/software-library/items/${itemId}`, {
      method: 'PUT',
      body: JSON.stringify(payload)
    }),
  updateAdminTenantSoftwareLibraryItem: (
    tenantId: string,
    itemId: string,
    payload: UpsertSoftwareLibraryItemRequest
  ) =>
    apiFetch<SoftwareLibraryItemResponse>(
      `/api/v1/admin/tenants/${tenantId}/software-library/items/${itemId}`,
      {
        method: 'PUT',
        body: JSON.stringify(payload)
      }
    ),
  deleteAdminGlobalSoftwareLibraryItem: (itemId: string) =>
    apiFetch<void>(`/api/v1/admin/software-library/items/${itemId}`, { method: 'DELETE' }),
  deleteAdminTenantSoftwareLibraryItem: (tenantId: string, itemId: string) =>
    apiFetch<void>(`/api/v1/admin/tenants/${tenantId}/software-library/items/${itemId}`, {
      method: 'DELETE'
    }),

  listSoftwareLibraryV2: async (params: Record<string, any> = {}) => {
    try {
      return await apiFetch<SoftwareLibraryListResponse>(`/api/v1/admin/software-library${buildQueryString(params)}`)
    } catch (err) {
      const apiErr = err as ApiError
      if (apiErr?.status !== 404) throw err

      const scope = String(params.scope || 'all').toLowerCase()
      const legacyParams = {
        q: params.search,
        include_inactive: params.include_inactive,
        limit: params.limit,
        offset: params.offset
      }
      if (scope === 'global') {
        return api.listGlobalSoftwareLibrary(legacyParams)
      }
      if (scope === 'local') {
        const local = await api.listTenantSoftwareLibrary(legacyParams)
        return { ...local, items: (local.items || []).map((it) => ({ ...it, scope: it.scope || 'local' })) }
      }
      const [globalItems, localItems] = await Promise.all([
        api.listGlobalSoftwareLibrary(legacyParams),
        api.listTenantSoftwareLibrary(legacyParams).catch(() => ({ items: [] as SoftwareLibraryListItem[] }))
      ])
      return {
        items: [
          ...(globalItems.items || []).map((it) => ({ ...it, scope: it.scope || 'global' })),
          ...(localItems.items || []).map((it) => ({ ...it, scope: it.scope || 'local' }))
        ]
      }
    }
  },
  getSoftwareLibraryItemV2: async (itemId: string) => {
    try {
      return await apiFetch<SoftwareLibraryItemResponse>(`/api/v1/admin/software-library/${itemId}`)
    } catch (err) {
      const apiErr = err as ApiError
      if (apiErr?.status !== 404) throw err
      try {
        return await api.getSoftwareLibraryItem({ id: itemId, scope: 'local' })
      } catch {
        return api.getSoftwareLibraryItem({ id: itemId, scope: 'global' })
      }
    }
  },
  listSoftwareLibraryVersions: (itemId: string) =>
    apiFetch<SoftwareLibraryVersionsListResponse>(`/api/v1/admin/software-library/${itemId}/versions`),
  getSoftwareLibraryVersion: (versionId: string) =>
    apiFetch<SoftwareLibraryVersionResponse>(`/api/v1/admin/software-library/versions/${versionId}`),
  createSoftwareLibraryVersion: (itemId: string, payload: { definition_json: Record<string, unknown>; message?: string }) =>
    apiFetch<SoftwareLibraryVersionResponse>(`/api/v1/admin/software-library/${itemId}/versions`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  publishSoftwareLibraryVersion: (versionId: string) =>
    apiFetch<{ version: SoftwareLibraryVersionSummary; item: SoftwareLibraryItemDetail }>(`/api/v1/admin/software-library/versions/${versionId}/publish`, { method: 'POST' }),
  setSoftwareLibraryLatestVersion: (itemId: string, versionId: string) =>
    apiFetch<SoftwareLibraryItemResponse>(`/api/v1/admin/software-library/${itemId}/set-latest`, {
      method: 'POST',
      body: JSON.stringify({ version_id: versionId })
    }),
  cloneGlobalSoftwareLibraryItem: (itemId: string, payload: { new_name?: string; notes?: string } = {}) =>
    apiFetch<SoftwareLibraryItemResponse>(`/api/v1/admin/software-library/${itemId}/clone`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  rebaseSoftwareLibraryItem: (itemId: string) =>
    apiFetch<SoftwareLibraryVersionResponse>(`/api/v1/admin/software-library/${itemId}/rebase`, { method: 'POST' }),
  whereUsedSoftwareLibraryItem: (itemId: string) =>
    apiFetch<SoftwareWhereUsedResponse>(`/api/v1/admin/software-library/${itemId}/where-used`),

  // Script Library (tenant-scoped by default; global scope may require superadmin)
  listScriptLibraryItems: (params: Record<string, any> = {}) =>
    apiFetch<ScriptLibraryItemsListResponse>(`/api/v1/admin/script-library${buildQueryString(params)}`),
  getScriptLibraryItem: (itemId: string) =>
    apiFetch<ScriptLibraryItemResponse>(`/api/v1/admin/script-library/${itemId}`),
  getScriptLibraryBody: async (itemId: string) => {
    const resp = await apiFetch<ScriptLibraryItemResponse>(`/api/v1/admin/script-library/${itemId}`)
    return { body: resp.item.body, sha256: resp.item.sha256 }
  },
  createScriptLibraryItem: (payload: UpsertScriptLibraryItemRequest) =>
    apiFetch<ScriptLibraryItemResponse>('/api/v1/admin/script-library', {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  deleteScriptLibraryItem: (itemId: string) =>
    apiFetch<void>(`/api/v1/admin/script-library/${itemId}`, { method: 'DELETE' }),
  listScriptLibraryVersions: (itemId: string) =>
    apiFetch<ScriptLibraryVersionsListResponse>(`/api/v1/admin/script-library/${itemId}/versions`),
  getScriptLibraryVersion: (versionId: string) =>
    apiFetch<ScriptLibraryVersionResponse>(`/api/v1/admin/script-library/versions/${versionId}`),
  createScriptLibraryVersion: (itemId: string, payload: CreateScriptVersionRequest) =>
    apiFetch<ScriptLibraryVersionResponse>(`/api/v1/admin/script-library/${itemId}/versions`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  publishScriptLibraryVersion: (versionId: string) =>
    apiFetch<ScriptVersionPublishResponse>(`/api/v1/admin/script-library/versions/${versionId}/publish`, {
      method: 'POST'
    }),
  setScriptLibraryLatestVersion: (itemId: string, versionId: string) =>
    apiFetch<ScriptLibraryItemResponse>(`/api/v1/admin/script-library/${itemId}/set-latest`, {
      method: 'POST',
      body: JSON.stringify({ version_id: versionId })
    }),
  cloneGlobalScriptLibraryItem: (itemId: string, payload: CloneScriptRequest = {}) =>
    apiFetch<ScriptLibraryItemResponse>(`/api/v1/admin/script-library/${itemId}/clone`, {
      method: 'POST',
      body: JSON.stringify(payload)
    }),
  rebaseScriptLibraryItem: (itemId: string) =>
    apiFetch<ScriptLibraryVersionResponse>(`/api/v1/admin/script-library/${itemId}/rebase`, {
      method: 'POST'
    }),
  whereUsedScriptLibraryItem: (itemId: string) =>
    apiFetch<ScriptWhereUsedResponse>(`/api/v1/admin/script-library/${itemId}/where-used`),
  deprecateScriptLibraryItem: (itemId: string) =>
    apiFetch<ScriptLibraryItemResponse>(`/api/v1/admin/script-library/${itemId}/deprecate`, {
      method: 'POST'
    })
}
