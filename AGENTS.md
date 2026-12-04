# RiskDesk project instructions

## Requested audits

For a requested whole-project, business-logic, security or model-risk audit, start with `docs/audit/README.md`. It routes to pinned BMAD/wshobson references and RiskDesk finance/Model Risk roles. Use them only for the requested audit; ordinary development does not require an audit ceremony.

Audit findings require current-code evidence and an explicit expectation. Distinguish confirmed defects, product decisions, research limitations and hypotheses. Existing tests and documentation do not automatically establish correct business behavior. Review the current branch, not only its diff.

An audit request authorizes read-only inspection and isolated non-destructive checks. It does not authorize fixing application code, changing live user/data/model state, running destructive database suites against configured services, committing, pushing or publishing findings.
