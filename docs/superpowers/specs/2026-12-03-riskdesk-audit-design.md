# RiskDesk audit design

## Intent and authorization

The user selected BMAD for business/architecture, wshobson technical agents, and RiskDesk-specific finance and Model Risk roles. Implement that selection and carry out a first read-only audit of `codex/bankruptcy-prediction`. Application fixes remain separate from this audit.

## Approach

Use a repository-scoped audit playbook with pinned, attributed upstream role references. Adapt BMAD Mary's evidence/assumption analysis and Winston's requirements/architecture trade-offs to a codebase audit. Select wshobson code review, security and performance profiles. Install selected standalone upstream skills under `.agents/skills/` through the skill installer. Define finance and Model Risk as project-specific role documents, not global skills.

This is a lightweight source-based integration, not an installation or execution of the complete BMAD runtime, ticketing system or facilitation engine. Full BMAD setup introduces unrelated workflow/configuration; CrewAI/MetaGPT adds an application runtime unnecessary for this review. Upstream profiles are references, not authority to change code, install tools, contact services or post findings externally.

## Scope and constraints

- Preserve the current branch and all application source, model artifacts and data.
- Read current implementation; historical documentation and prior test reports are evidence to verify, not proof of current behavior.
- Separate confirmed defects, design decisions, research limitations and unverified hypotheses.
- Trace each confirmed finding to current code, a concrete trigger, expected behavior with its basis, impact and verification status.
- Keep two model contracts distinct: HOSE/HNX accounting distress and US bankruptcy research; neither is automatically a calibrated probability of legal default.
- Do not expose `.env`, passwords, JWTs, personal data or submitted statements in reports.
- No live data mutations, destructive database tests, source fixes, commits or pushes as part of the audit.
- Independent reviewers may read files and return findings; only the coordinator writes the combined report.

## Deliverables

`docs/audit/README.md`: invocation, role/source routing and report contract. `docs/audit/roles/`: finance and Model Risk lenses. `docs/audit/sources/`: exact upstream references, licenses and SHA256 lock. `.agents/skills/`: selected existing upstream review skills. `AGENTS.md`: narrowly scoped audit entry point. `docs/audit/reports/`: first audit, coverage, evidence and pending decisions.

## Validation

Verify source hashes, skill frontmatter, local references and Git scope. Exercise protocol on realistic scenarios and independently review actual code. Run available focused non-destructive tests and report unavailable environments explicitly. Do not call a full-stack audit complete if runtime, security scanning or UI checks were not executed.
