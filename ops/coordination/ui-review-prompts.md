# UI Review Prompts

Use this workflow when the task is a UI or UX planning/refactor pass and the reviewers should exchange structured JSON instead of prose.

## Required Evidence

- Run the relevant Playwright visual coverage before proposing changes.
- Save the pre-pass evidence in the task manifest under `ui_review.playwright.pre_pass`.
- Require a matching post-pass in `ui_review.playwright.post_pass` before implementation signoff.

Render the packet as JSON:

```bash
python3 scripts/ops/review_task.py render-packet \
  --task-file ops/coordination/tasks/<date>-<component>-ui-review.yaml \
  --format json
```

## Recommended Round Order

1. Codex prepares the canonical task manifest with screenshots, user complaints, constraints, and code paths.
2. Gemini returns the first competing proposal in strict JSON using `UI_REVIEW_EXCHANGE_TEMPLATE.json`.
3. Codex replies in the same JSON shape, accepting/rejecting plan items and tightening constraints.
4. Gemini responds with a revised plan in the same JSON shape.
5. Codex writes the final synthesis in `UI_REVIEW_SYNTHESIS_TEMPLATE.json` and records the decision in `docs/status/`.

## Gemini Proposal Prompt

```text
You are reviewing a UI refactor packet. Return JSON only.

Packet:
<paste ops/coordination/review-packets/<packet>.json>

Your job:
- propose a competing UI plan for the supplied screens
- focus on information hierarchy, operator comprehension, empty-state truthfulness, interaction clarity, and consistency
- preserve the existing color system unless the packet explicitly permits changes
- do not propose gradients, visual theme swaps, or net-new feature scope
- use the supplied screenshots and code paths as evidence
- return valid JSON using ops/coordination/review-results/UI_REVIEW_EXCHANGE_TEMPLATE.json
```

## Codex Challenge Prompt

```text
You are reconciling a UI proposal. Return JSON only.

Packet:
<paste packet JSON>

Prior reviewer output:
<paste Gemini JSON>

Your job:
- challenge vague or high-risk suggestions
- tighten the implementation into a low-risk refactor plan
- explicitly call out what should stay unchanged
- add precise acceptance criteria and Playwright checks per plan item
- return valid JSON using ops/coordination/review-results/UI_REVIEW_EXCHANGE_TEMPLATE.json
```

## Gemini Revision Prompt

```text
You are revising a UI proposal after challenge. Return JSON only.

Packet:
<paste packet JSON>

Prior reviewer output:
<paste Gemini round 1 JSON>

Challenge output:
<paste Codex JSON>

Your job:
- keep only durable points that survive the challenge
- revise or drop weak suggestions instead of defending them by default
- sharpen sequencing for a slight refactor rather than a rewrite
- return valid JSON using ops/coordination/review-results/UI_REVIEW_EXCHANGE_TEMPLATE.json
```

## Codex Synthesis Prompt

```text
Reconcile these UI review rounds. Return JSON only.

Packet:
<paste packet JSON>

Gemini round 1:
<paste Gemini JSON>

Codex challenge:
<paste Codex JSON>

Gemini round 2:
<paste Gemini revised JSON>

Your job:
- accept or reject plan items with reasons
- produce one implementation-ready UI plan
- set the signoff state:
  - blocked
  - reviewed_pending_design
  - ready_for_implementation
  - implementation_in_progress
  - implementation_verified
- include the required post-implementation Playwright evidence
- return valid JSON using ops/coordination/review-results/UI_REVIEW_SYNTHESIS_TEMPLATE.json
```
