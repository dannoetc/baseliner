# Evidence Closure Model

Baseliner closes compliance gaps by linking control posture to executable policy and run evidence.

## Closure chain

1. **Control signal detected**
2. **Mapped to policy/task**
3. **Target assigned**
4. **Execution attempted**
5. **Remediation verified**
6. **Evidence captured/exported**

## Required data links

- Control -> policy resource mapping
- Policy/resource -> assignment target
- Assignment -> run/run_item outcomes
- Run evidence -> compliance control status
- Exception/waiver records -> status adjustments

## UI expectations

- Compliance views must show policy linkage and device-friendly labels.
- Drilldown should expose evidence IDs and jump paths to run details.
- Remediation timeline must differentiate queued/running/succeeded/failed.

## Audit requirement

For every enforced change, operators should be able to answer:

- what changed,
- why it changed,
- when it changed,
- which control it satisfied,
- what evidence proves outcome.
