# RiskDesk product UI readiness Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans or subagent-driven-development. Work in isolated file groups; integrate and verify once before Preview handoff.

**Goal:** Make all desktop/PWA surfaces understandable to end users, preserving the current design, financial meaning and functionality.
**Architecture:** Reuse the existing React components and tokens. Centralize safe, actionable error presentation and labels; refine visible copy/tooltips by page group. No request, schema, algorithm, data or permission changes.
**Tech Stack:** React/TypeScript/CSS, Node unit tests, Playwright WebKit + Chromium, Vercel Preview.
**Spec:** Latest user's product-readiness brief in this chat; approved RiskDesk visual system remains authoritative.

## Global constraints
- Only codex/mobile-pwa and Preview. No main merge/push, Production or backend/config/database/account changes.
- Preserve meaningful scientific warnings, model limits, units, data sources and failure states. No fabricated successes or data.
- User-facing terminology: Người dùng / Thành viên / Quản trị viên. Internal role identifiers stay unchanged.
- Technical errors/identifiers stay internal; admin operational details only in authorized, relevant sections.

## Tasks
- [x] Shared UI: audit/sanitize dynamic errors; translate validation field labels; retain diagnostics without rendering; clean auth/reset debug prompts, loading/empty states and navigation labels.
- [x] Member pages and charts: refine copy/help while preserving scientific claims and warnings. Independent member_ui_copy worker owns six pages/company charts.
- [x] Model/admin pages: clarify statistical terms and controls, remove development notes/raw debug output; retain admin functionality. Independent model_ui_copy worker owns five pages.
- [x] Remaining chart/form/import helpers: translate exposed fields and explain essential financial terminology; fix evidenced wrapping/spacing defects using scoped CSS only.
- [x] Meaningful unit tests for error privacy/actionability and immutable requests/roles; compile/build/PWA gate. Review all changed diffs for functional changes.
- [x] Read-only/mocked browser matrix for all routes, three groups, desktop/iPhone, light/dark, loading/error/empty/form/chart/dialog states; before/after evidence. No real backend writes. Verify real public endpoint and PWA static assets/offline shell.
- [x] Deploy Preview, verify exact URL/commit; document before/after table, covered screens, results and explicit remaining physical-device/content limitations. Preserve prior Preview as rollback.

Verified:63 frontend tests, TypeScript/build/PWA gate;32 browser groups,266 display/state checks across three user groups, no browser errors. Preview6fcpagwz7, frontend0de34d2. Report `docs/product-ui-readiness-2026-12-09.md`. General backend integration CI blocked by unavailable pinned SQL image; no backend fix or Production action attempted.
