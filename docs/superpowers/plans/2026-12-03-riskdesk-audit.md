# RiskDesk audit implementation plan

> **For agentic workers:** Use superpowers:executing-plans for inline setup and independent read-only reviewers for audit coverage.

**Goal:** Establish and use the audit roles selected by the user on the current RiskDesk branch.

**Architecture:** Project-scoped playbook plus pinned upstream references and selected standalone review skills; independent domain/technical passes with coordinator verification.

**Tech Stack:** Markdown, TOML, JSON, Git, Python validation, existing Python/Node tests.

**Spec:** `docs/superpowers/specs/2026-12-03-riskdesk-audit-design.md`

## Global constraints

Keep the branch and application implementation unchanged. No live data writes, commits, pushes or external reports. Label incomplete verification. Finance rules are hypotheses until traced to a contract or justified arithmetic.

## Review focus

- Cross-user authorization and ownership through actual endpoints.
- Same fiscal year/model contract across score, threshold, screening, alerts and reports.
- Research labels, horizon, units and score interpretation.
- Job retries, transactions, caches and concurrent promotion.
- Distinguish deliberate product policy from reproducible defects.

## Tasks

- [x] Capture a baseline protocol scenario; author project-specific roles only where they add domain context.
- [x] Snapshot BMAD analyst/architect and selected wshobson references at exact commits, including licenses and hashes; install standalone upstream review skills locally.
- [x] Write the playbook, finance/Model Risk roles, finding template and conditional root audit instructions.
- [x] Independently inspect business/security, architecture/data and financial/model logic; validate candidate findings against current files.
- [x] Run feasible focused tests, verify sources/links/scope, and write the first audit with coverage limits and prioritized findings.

## Execution ledger

- Ruling: implement in the current checkout because the requested deliverables are audit instructions/reports, not feature changes; preserve the selected branch and leave changes uncommitted. Cost: docs coexist with the application checkout; final Git verification confirms tracked app files untouched.
- Ruling: use reference-based BMAD adapters rather than native BMAD runtime; this keeps audit setup scoped and avoids introducing ticket/config workflows. Cost: native BMAD facilitation/ticket commands are not installed or claimed.
- Baseline synthetic reviewer correctly rejected forced findings without new guidance. No new general-purpose skill was authored; finance/Model Risk are project-specific role references.
- Existing standalone wshobson skills installed locally; Codex-incompatible top-level version moved into metadata, with original/adapted hashes recorded.
- Three read-only reviewers completed; coordinator independently reproduced the three reported cases and offline healthy-current warning counts.
- Fresh tests: frontend 16 pass; TypeScript/Vite build pass; focused backend 25 pass/10 skip; research 7 pass/2 skip. Direct local US artifact probes cover two examples, explanation additivity and checksum rejection.
- Source verification: 12 locked files match SHA256; BMAD TOML and local Markdown links parse/resolve; tracked application files have no diff.
- Final report: `docs/audit/reports/2026-12-03-riskdesk-initial.md`; runtime/deployment/load/visual checks remain explicitly outside this first audit.
- Independent final reviewer challenged RD-001: UI distinguishes model threshold from observed accounting condition, and no mandatory gating contract exists. Accepted correction: RD-001 is a policy/Model Risk concern, not a confirmed defect. Final findings: RD-002 current P2 defect; RD-003 conditional P2 defect; RD-001 decision without defect severity.
