export type IconKey =
  | 'drift'
  | 'routing'
  | 'evidence'
  | 'fleet'
  | 'policy'
  | 'automation'
  | 'library'
  | 'script'
  | 'control'
  | 'integration'

export type ProblemCard = {
  title: string
  copy: string
  href: string
  icon: IconKey
}

export const problemSelectorCards: ProblemCard[] = [
  {
    title: 'Drift Visibility Breaks Across Tenants',
    copy: 'Find slippage early and route ownership before backlog and blast radius stack up.',
    href: '/solutions#drift-control',
    icon: 'drift',
  },
  {
    title: 'Rollout Safety Depends on Human Memory',
    copy: 'Move from audit to enforce through a repeatable workflow instead of ad-hoc operator judgment.',
    href: '/solutions#rollout-safety',
    icon: 'policy',
  },
  {
    title: 'Audit Readiness Arrives Too Late',
    copy: 'Package proof from real execution events so reviews do not turn into spreadsheet drills.',
    href: '/solutions#evidence-closure',
    icon: 'evidence',
  },
]

export const homeValuePillars = [
  {
    title: 'Stop Drift Before It Compounds',
    copy: 'Detect posture slippage early and route action to the right policy owner before blast radius grows.',
    icon: 'drift' as const,
  },
  {
    title: 'Run Multi-Tenant Fleets Without UI Thrash',
    copy: 'Work policy design, rollout, and assignment decisions from one consistent operator workflow.',
    icon: 'fleet' as const,
  },
  {
    title: 'Promote To Enforce With Evidence, Not Hope',
    copy: 'Audit-first sequencing keeps rollout velocity high while reducing accidental impact.',
    icon: 'evidence' as const,
  },
]

export const workflowSteps = ['Detect', 'Route', 'Remediate', 'Verify', 'Export']

export const outcomeCards = [
  {
    value: '<24h',
    label: 'Median drift-to-closure target',
    qualifier: 'Measured on repeated-failure cohorts',
    copy: 'From first signal to validated state change with explicit owner lineage.',
  },
  {
    value: '>95%',
    label: 'Evidence readiness at handoff',
    qualifier: 'Includes control linkage + exception context',
    copy: 'Control mapping, run outcomes, and exception context assembled for review.',
  },
  {
    value: '100%',
    label: 'Promotion gates backed by telemetry',
    qualifier: 'Audit-first sequencing across rollout stages',
    copy: 'Move from audit to enforce only when observed impact matches rollout intent.',
  },
]

export const proofRail = [
  {
    title: 'Run Lineage',
    copy: 'Policy intent, assignment scope, and execution outcomes stay connected.',
  },
  {
    title: 'Owner Routing',
    copy: 'Drift clusters map directly to accountable policy owners.',
  },
  {
    title: 'Review Ready',
    copy: 'Evidence exports are generated on cadence, not only during fire drills.',
  },
]

export type SolutionsDifferentiator = {
  title: string
  copy: string
  icon: IconKey
}

export const solutionsDifferentiators: SolutionsDifferentiator[] = [
  {
    title: 'Multi-Source Signal Correlation',
    copy:
      'Normalize posture and risk signals from Intune, Defender, OpenVAS, and adjacent tooling into one prioritized queue with direct ownership routing.',
    icon: 'integration',
  },
  {
    title: 'Closure-Native Operator Workflow',
    copy:
      'Run detection, owner assignment, remediation, validation, and export in one control loop that keeps policy intent attached to real execution outcomes.',
    icon: 'routing',
  },
  {
    title: 'Deep Library + Script Governance',
    copy:
      'Version and govern software and scripts as first-class operational assets, so patch currency and compliance posture stay linked instead of drifting apart.',
    icon: 'library',
  },
]

export type SolutionSpotlight = {
  id: string
  title: string
  tagline: string
  whoItsFor: string
  pain: string
  approach: string
  stepRail: string[]
  enablement: string[]
  capabilities: string[]
  beforeLabel: string
  beforeState: string
  afterLabel: string
  afterState: string
  icon: IconKey
}

export const solutionSpotlights: SolutionSpotlight[] = [
  {
    id: 'drift-control',
    title: 'Contain Drift Before It Turns Into Queue Chaos',
    tagline: 'Prioritize failure patterns, route clear ownership, and close fast.',
    whoItsFor: 'MSP operators handling noisy multi-tenant drift queues and delayed ownership handoffs.',
    pain:
      'Cross-tenant posture regressions pile up quickly when operators have to reconcile scattered dashboards before deciding what matters and who owns it.',
    approach:
      'Baseliner links control signal, policy intent, target scope, and remediation workflow in one surface so each drift cluster has explicit ownership and closure tracking.',
    stepRail: [
      'Fuse signal noise into owner-ready drift clusters.',
      'Route each cluster with assignment context attached.',
      'Verify closure from run telemetry and export proof.',
    ],
    enablement: [
      'Collapse noisy posture deltas into actionable drift clusters.',
      'Route each cluster to a policy owner with assignment context attached.',
      'Track closure from first signal through verified run outcome.',
    ],
    capabilities: [
      'Compliance snapshots mapped to controls',
      'Device and dynamic group targeting',
      'Assignment-aware run telemetry and drilldown',
      'Incident and run workflow coordination',
    ],
    beforeLabel: 'Before',
    beforeState: 'Scattered triage and unclear ownership paths',
    afterLabel: 'With Baseliner',
    afterState: 'Owner-routed drift closure with deterministic evidence trail',
    icon: 'drift',
  },
  {
    id: 'rollout-safety',
    title: 'Ship Baseline Changes Without Rollout Roulette',
    tagline: 'Keep deployment speed high without widening operational risk.',
    whoItsFor: 'Teams promoting baseline changes who need audit-first rollout discipline.',
    pain:
      'Baseline changes often move too quickly from draft to broad enforcement, creating avoidable endpoint impact and stressful rollback decisions.',
    approach:
      'Baseliner enforces audit-first rollout with structured onboarding plans, staged promotion gates, and safety controls that prevent risky scope jumps.',
    stepRail: [
      'Define rollout mode and staged assignment strategy.',
      'Promote only when observed impact matches intent.',
      'Rollback deterministically if telemetry regresses.',
    ],
    enablement: [
      'Define rollout mode and strategy before broad assignment.',
      'Promote only after observed impact matches rollout intent.',
      'Rollback deterministically when telemetry indicates regression.',
    ],
    capabilities: [
      'Onboarding plans with audit/enforce modes',
      'Canary and staged rollout orchestration',
      'Maintenance windows and automation suppression',
      'Set-latest rollback patterns in software and script libraries',
    ],
    beforeLabel: 'Before',
    beforeState: 'Promotion decisions depend on tribal memory',
    afterLabel: 'With Baseliner',
    afterState: 'Stage-gated promotions with controlled rollback paths',
    icon: 'policy',
  },
  {
    id: 'evidence-closure',
    title: 'Produce Audit Evidence at Operational Speed',
    tagline: 'Generate review-ready proof from the same workflows doing the work.',
    whoItsFor: 'Service and compliance leads who need fast evidence turnover without manual rebuilds.',
    pain:
      'Reviews stall when evidence is assembled manually after changes land and no longer reflects the real control and remediation lifecycle.',
    approach:
      'Baseliner captures control mapping, run outcomes, and exception context inline with daily operations so exports are ready without reconstruction work.',
    stepRail: [
      'Capture control lineage as runs execute.',
      'Track exceptions and waivers inside remediation flow.',
      'Export ready-to-review evidence without reconstruction.',
    ],
    enablement: [
      'Attach evidence lineage to every run and control outcome.',
      'Track exceptions and waivers in the same workflow as remediation.',
      'Export proof packages without rebuilding history manually.',
    ],
    capabilities: [
      'Run-level and control-level evidence exports',
      'Exception governance and waiver tracking',
      'Signed webhook payload metadata',
      'Scorecards, trends, and scheduled export jobs',
    ],
    beforeLabel: 'Before',
    beforeState: 'Audit prep becomes a last-minute reconstruction sprint',
    afterLabel: 'With Baseliner',
    afterState: 'Evidence is continuously assembled as part of operations',
    icon: 'evidence',
  },
  {
    id: 'multi-tenant-scale',
    title: 'Scale Multi-Tenant Operations Without Fragmenting Control',
    tagline: 'Coordinate catalogs, release behavior, and node operations from one plane.',
    whoItsFor: 'MSP platform teams governing many isolated customer instances at once.',
    pain:
      'As instance count grows, catalog consistency, rollout discipline, and governance drift apart across customer environments.',
    approach:
      'Baseliner control plane coordinates instance lifecycle, node placement, global feed publication, and cross-instance rollout workflows with traceability built in.',
    stepRail: [
      'Publish curated global assets with revision integrity.',
      'Coordinate rollout behavior across isolated instances.',
      'Trace sync, provisioning, and release actions centrally.',
    ],
    enablement: [
      'Publish curated software and script assets with revision integrity.',
      'Coordinate release behavior across isolated customer instances.',
      'Retain traceability for provisioning, sync, and rollout actions.',
    ],
    capabilities: [
      'Instance and node lifecycle operations',
      'GLOBAL feed publishing with signed revisions',
      'Global software and script curation workflows',
      'Environment sync and provisioning job traces',
    ],
    beforeLabel: 'Before',
    beforeState: 'Per-instance drift in catalogs, workflows, and release controls',
    afterLabel: 'With Baseliner',
    afterState: 'Centralized coordination with instance-level isolation intact',
    icon: 'control',
  },
]

export type SolutionProofPoint = {
  title: string
  copy: string
  icon: IconKey
}

export const solutionsProofPoints: SolutionProofPoint[] = [
  {
    title: 'Ownership Clarity',
    copy: 'Every issue carries an owner, policy context, and execution lineage from signal to closure.',
    icon: 'routing',
  },
  {
    title: 'Promotion Discipline',
    copy: 'Rollout decisions are made against observed impact and explicit gates, not guesswork.',
    icon: 'policy',
  },
  {
    title: 'Evidence On Demand',
    copy: 'Exportable proof is produced from live workflow artifacts, not rebuilt at review time.',
    icon: 'evidence',
  },
]

export const solutionsProblems = [
  {
    id: 'drift-control',
    title: 'Contain Drift Before It Turns Into Incident Volume',
    pain: 'Operators lose hours triaging posture regressions across tenants because signals, ownership, and action paths are fragmented.',
    approach:
      'Baseliner ties control signals to policy intent, target scope, and remediation action in one loop so each drift cluster has clear ownership.',
    capabilities: [
      'Compliance snapshot and control linkage',
      'Device and dynamic group targeting',
      'Assignment-aware run telemetry and run detail drilldown',
      'Incident and run workflows for fast operator follow-through',
    ],
    icon: 'drift' as const,
  },
  {
    id: 'rollout-safety',
    title: 'Ship Baseline Changes Without Rollout Roulette',
    pain: 'Policy edits often jump straight to broad enforcement, causing avoidable impact and rollback stress.',
    approach:
      'Baseliner keeps rollout audit-first with onboarding plans, canary/staged strategy, and explicit promotion gates.',
    capabilities: [
      'Onboarding plans with mode and rollout strategy',
      'Policy + assignment orchestration from one operator flow',
      'Maintenance windows and automation suppression guardrails',
      'Deterministic set-latest rollback patterns in libraries',
    ],
    icon: 'policy' as const,
  },
  {
    id: 'evidence-closure',
    title: 'Produce Proof at Operational Speed',
    pain: 'Audit and customer reviews stall when evidence is disconnected from the actual change lifecycle.',
    approach:
      'Baseliner preserves evidence chain data from control mapping through execution outcome and export artifacts.',
    capabilities: [
      'Run-level and control-level evidence exports',
      'Exception governance and waiver tracking',
      'Webhook payloads with signed event metadata',
      'Report scorecards, trends, and export jobs',
    ],
    icon: 'evidence' as const,
  },
  {
    id: 'multi-tenant-scale',
    title: 'Scale Customer Operations Without Fragmenting Control',
    pain: 'MSPs running many isolated instances struggle to keep releases, catalogs, and governance consistent.',
    approach:
      'Baseliner control plane coordinates instance lifecycle, node placement, global feed publishing, and cross-instance rollout workflows.',
    capabilities: [
      'Control plane instance and node operations',
      'GLOBAL feed with signed revisions and sync guardrails',
      'Global software and script curation workflows',
      'Environment sync and provisioning job traces',
    ],
    icon: 'control' as const,
  },
]

export const platformFeatureGroups = [
  {
    title: 'Policy and Rollout Control',
    subtitle: 'Design desired state and move safely from audit to enforce.',
    icon: 'policy' as const,
    bullets: [
      'Policy Center with task-template authoring and advanced editing',
      'Onboarding plans with canary, staged, and immediate rollout strategies',
      'Group and assignment priority handling for deterministic policy resolution',
      'Tenant-aware operations model with explicit rollout sequencing',
    ],
  },
  {
    title: 'Compliance and Evidence Closure',
    subtitle: 'Tie remediation outcomes to exportable proof artifacts.',
    icon: 'evidence' as const,
    bullets: [
      'Compliance snapshots, exceptions, and approval flows',
      'Evidence exports in machine-readable and operator-readable formats',
      'Runs, logs, and timeline drilldown for what/why/when traceability',
      'Report scorecards, trends, and recurring export workflows',
    ],
  },
  {
    title: 'Automation and Incident Response',
    subtitle: 'Convert repeated failures into guided, guarded auto-remediation.',
    icon: 'automation' as const,
    bullets: [
      'Repeated-failure heuristic playbook triggering',
      'Policy resource-level remediation rules and fix script hooks',
      'Automation windows and schedules for maintenance-safe execution',
      'Remediation playbook status, retry, resume, and cancel operations',
    ],
  },
  {
    title: 'Deep Software Library',
    subtitle: 'Curate software definitions with immutable versions and provenance.',
    icon: 'library' as const,
    bullets: [
      'GLOBAL and LOCAL scopes with clone and rebase workflows',
      'Published immutable versions with definition hashes',
      'Where-used and deletion safety for operational integrity',
      'Version pinning and latest controls for predictable rollbacks',
    ],
  },
  {
    title: 'Deep Script Library',
    subtitle: 'Version, pin, and audit scripts as first-class policy resources.',
    icon: 'script' as const,
    bullets: [
      'Immutable published script revisions with SHA provenance',
      'GLOBAL templates plus LOCAL customization flows',
      'Set-latest rollback and controlled rebase model',
      'Run/evidence linkage to script identity and version metadata',
    ],
  },
  {
    title: 'Control Plane Scale Operations',
    subtitle: 'Manage customer instance fleets with central operational controls.',
    icon: 'control' as const,
    bullets: [
      'Instance provisioning jobs and step traces',
      'Node inventory, placement, and lifecycle controls',
      'Global catalog and feed publishing workflows',
      'Sync/freeze orchestration and environment-level release discipline',
    ],
  },
]

export const integrationBlocks = [
  {
    title: 'Microsoft Stack Coexistence',
    copy:
      'Run Baseliner alongside Intune and Autopilot without replacing your core endpoint stack. Use Baseliner for lifecycle control, remediation, and proof closure on top of existing enrollment and policy investment.',
    icon: 'integration' as const,
  },
  {
    title: 'Webhook-Driven Workflows',
    copy:
      'Emit signed events for run failures, drift detection, remediation playbooks, and device status to downstream PSA/RMM/ticketing workflows with retry/backoff semantics.',
    icon: 'routing' as const,
  },
  {
    title: 'API-First Operations',
    copy:
      'Every major operation surface from policies, groups, runs, compliance, exports, and library workflows can be orchestrated through documented API contracts.',
    icon: 'automation' as const,
  },
  {
    title: 'Global Feed and Catalog Delivery',
    copy:
      'Curate global software and script assets centrally, sign revisions, and distribute them across isolated instances with validation and publish guardrails.',
    icon: 'library' as const,
  },
]

export const resourceCollections = [
  {
    title: 'Implementation and Operations Playbooks',
    copy: 'Customer instance ops, remediation automation, evidence workflows, and rollout guardrails.',
    links: [
      { label: 'Open Documentation Hub', href: 'https://docs.baselinerops.com' },
      { label: 'Instance Operations Guide', href: 'https://docs.baselinerops.com' },
      { label: 'Remediation Automation', href: 'https://docs.baselinerops.com' },
    ],
  },
  {
    title: 'API and Configuration References',
    copy: 'Endpoint contracts, auth patterns, configuration knobs, and operational health interfaces.',
    links: [
      { label: 'API Reference', href: 'https://docs.baselinerops.com' },
      { label: 'Configuration Reference', href: 'https://docs.baselinerops.com' },
      { label: 'Policy Schema Reference', href: 'https://docs.baselinerops.com' },
    ],
  },
  {
    title: 'Library and Control Plane Guides',
    copy: 'Software/script curation model, feed publication, and control plane fleet workflows.',
    links: [
      { label: 'Software Library Model', href: 'https://docs.baselinerops.com' },
      { label: 'Script Library Model', href: 'https://docs.baselinerops.com' },
      { label: 'Control Plane Operations', href: 'https://docs.baselinerops.com' },
    ],
  },
]

export const resourceFaq = [
  {
    question: 'Does Baseliner replace Intune or Autopilot?',
    answer:
      'No. Baseliner is designed to run beside existing Microsoft endpoint tooling and strengthen policy rollout control, remediation flow, and evidence closure.',
  },
  {
    question: 'Can we run Baseliner in isolated customer instances?',
    answer:
      'Yes. Baseliner supports isolated tenant instance operations, with optional control-plane orchestration for multi-instance MSP scale.',
  },
  {
    question: 'How deep are software and script controls?',
    answer:
      'Both software and script libraries support immutable published versions, provenance hashes, where-used safety, clone/rebase workflows, and controlled rollback patterns.',
  },
]
