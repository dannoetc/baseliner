# Update Management Expansion Plan

Date: `2026-03-28`
Owner: `codex`
Status: `approved_for_implementation`

## Objective

Broaden the app-centric update workflow beyond Device Detail before doing another sharpening pass.

## Why This Next

- Device Detail now proves the ownership/freshness model works on live tenant data.
- The next useful product surface is the admin maintenance `Updates` panel because it already owns fleet-level update posture, manual actions, approval policy, detected offers, and command history.
- Expanding there lets operators use the same ownership vocabulary in a broader maintenance workflow without inventing a separate update model.

## Execution Order

1. `Phase 2a`: expand into `ui/src/components/admin/UpdatesPanel.tsx`
   - add a bounded applications-oriented maintenance view ahead of the raw offer table
   - use server-backed freshness and ownership fields from `GET /api/v1/admin/updates/offers`
   - preserve Software Library / Policy Detail drill-through where the existing identifiers are sufficient
   - keep overflow explicit instead of rendering unbounded tables

2. `Phase 2b`: sharpen after expansion
   - improve managed/unmanaged coverage framing
   - add update-to-policy onboarding suggestions for recurring unmanaged applications
   - revisit pagination/server-windowing if the broader surface proves too dense under live fleet data

## Expected Outcome

After `Phase 2a`, the maintenance surface should answer these questions without forcing the operator back into Device Detail:

- Which applications currently have updates available?
- Which of those are already managed by policy?
- Which are only represented in Software Library?
- Which are still ad hoc or unresolved?
- Where should the operator go next to govern the application properly?
