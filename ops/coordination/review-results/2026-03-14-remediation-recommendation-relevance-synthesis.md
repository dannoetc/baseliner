# Component Review Synthesis

- Synthesized by: `codex`
- Date: `2026-03-14`
- Component: `server remediation recommendation synthesis`
- Source packet: `ops/coordination/review-packets/2026-03-14-remediation-recommendation-relevance.md`
- Inputs:
  - Claude review: `ops/coordination/review-results/2026-03-14-remediation-recommendation-relevance-claude.md`
  - Gemini review: `ops/coordination/review-results/2026-03-14-remediation-recommendation-relevance-gemini.md`

## Accepted Findings

| ID | Type | Severity | Summary | Owner artifact |
|---|---|---|---|---|
| A-01 | `bug` | `S2` | Insight remediation can incorrectly fan out to all active tenant devices when `matched_device_ids` evidence is empty, despite the UI promising affected-device targeting. | `BUGS.md` |
| A-02 | `efficiency` | `S3` | Package recommendation matching still scans all active policies in Python and should move to indexed DB filtering before scale. | `TODO.md` |
| A-03 | `efficiency` | `S3` | Incident resource inference still loads full run-item histories to find the first failure. | `TODO.md` |
| A-04 | `ops` | `S4` | There is still no server-side telemetry for empty recommendation results, which makes missing inventory mappings hard to triage at scale. | `TODO.md` |

## Rejected / Merged Items

| Input ID | Disposition | Reason |
|---|---|---|
| Claude F-05 | `resolved_in_delta` | The remediation modal now shows an explicit “No direct policy match found” alert and has regression coverage. |
| Claude F-01 | `merged` | Same underlying scale issue as `A-02`. |
| Claude F-08 | `merged` | Same incident run-item scan issue as `A-03`. |
| Gemini F-03 | `accepted_as_followup` | Valid for aggregate insight design, but not accepted as a launch blocker without broader product confirmation that multi-resource insight recommendations should fan out. |
| Gemini F-05 | `rejected_for_now` | The current software guard is intentional for the fail-closed recommendation contract; more evidence is needed before relaxing it. |
| Gemini F-07 | `rejected_for_now` | The finding updates are not currently proven to create harmful operator-visible races; this is not elevated ahead of the targeting bug. |
| Gemini F-08 | `tracked_as_architecture_note` | Real longer-term weakness, but too broad for this delta gate. |

## Documentation Completeness

- Operator docs: Partially complete. The status doc now mentions the explicit no-match UI state, but support guidance for expected empty recommendations is still missing.
- Workflow/runbook coverage: The multi-model review loop is now complete once this synthesis is paired with the Gemini result file.
- Architecture context: Recommendation synthesis remains evidence-key-driven and should be revisited separately.
- Known-gap tracking: Launch blocker `A-01` is tracked in `BUGS.md`; scale/telemetry follow-ups are tracked in `TODO.md`.

## Signoff State

- Status: `reviewed_pending_docs`
- Required next actions:
  - complete one clean pytest verification pass for the new insight-targeting regression slice
  - update `BUG-20260314-003` from `fixed_pending_verify` to `resolved` after that pass
- Live verification still required:
  - none for the current delta until `A-01` is fixed locally

## Roadmap Placement

- Must fix before launch:
  - `A-01` insight remediation blast radius
- Must document before launch:
  - operator-facing explanation that recommendation lists may legitimately be empty
- Should improve before scale:
  - `A-02` package recommendation indexing / denormalization
  - `A-03` incident run-item filtering
  - `A-04` empty-recommendation telemetry
- Post-launch candidates:
  - aggregate multi-finding recommendation design
  - broader normalized signal abstraction
