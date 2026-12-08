# RiskDesk Mobile PWA Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. User explicitly authorized implementation against the approved prototype.

**Goal:** Ship an isolated, reversible RiskDesk PWA build with real APIs and the agreed guest/member/admin experience.
**Architecture:** Preserve existing React pages, charts and FastAPI services. Add a public aggregate-only entry point, a guest shell, mobile navigation and a build-versioned static-only service worker. Keep legacy role codes compatible and deploy only an isolated preview.
**Tech Stack:** React/TypeScript/Vite, FastAPI/SQLAlchemy/SQL Server, Docker Compose, static JavaScript service worker.
**Spec:** `docs/superpowers/specs/2026-12-08-mobile-pwa-design.md`

## Global Constraints

- No main push/merge, production mutation or shared database/Redis/volume/image tag.
- No DB enum migration; legacy viewer and analyst both receive member capabilities, admin remains exclusive.
- Never cache APIs, credentials or private responses; no automatic reload over an edited form.
- Preserve all business charts and actions; no demo data or reviewer controls in the application.
- HTTPS is required for installed PWA outside loopback; do not claim public deployment without a verified URL.

## Review Focus

Anonymous access to private endpoints; viewer accidentally receiving admin; unsafe post-login next URLs; service worker caching Authorization/API or an old shell; follow button becoming stale after delete/failure/reload.

### Task 1: Public aggregate and member authorization
Files: `backend/app/api/deps.py`, `backend/app/api/router.py`, `backend/app/modules/public/router.py`, `backend/app/modules/auth/service.py`, member-sensitive services, `backend/tests/modules/test_public_pwa.py`.
Interfaces: `GET /api/v1/public/overview` returns `{summary: Summary, trend: Trend}` only; authenticated existing role codes are backward compatible.
- [ ] Add failing tests for anonymous aggregate, private route 401, registration role analyst, viewer member permission and non-admin 403.
- [ ] Run targeted tests and confirm intended RED.
- [ ] Implement narrowly scoped public endpoint and member checks; update old policy assertions explicitly.
- [ ] Run backend regression against isolated SQL/Redis, commit.

### Task 2: Guest/mobile entry and real follow state
Files: `frontend/src/App.tsx`, `components/workspace-dialogs.tsx`, new visitor/mobile components and access helpers, `pages/companies.tsx`, `pages/company-profile.tsx`, role checks, mobile CSS and tests.
Interfaces: sanitize internal `next` paths; guest root calls only public overview; member workspace retains existing pages; follow memberships from real watchlists.
- [ ] Add failing tests for internal next validation and follow membership states.
- [ ] Implement guest overview/login gate/onboarding and mobile bottom navigation with existing UI primitives.
- [ ] Map viewer/analyst to Thành viên in frontend; preserve actual forms/charts and contract labels.
- [ ] Implement follow membership refresh and removals with API error/busy feedback; run frontend tests/build and commit.

### Task 3: Installable shell and safe updates
Files: `frontend/public/manifest.webmanifest`, icons, `src/pwa/service-worker.js`, PWA hook/banner/install page, `vite.config.ts`, `index.html`, nginx/Vercel headers, service worker VM tests.
Interfaces: Vite emits `/sw.js` with a build hash and explicit precache URLs; registration exposes online/update state; user-triggered update reloads only after consent about edited forms.
- [ ] Add failing worker tests proving API/Authorization/cross-origin bypass and offline shell/static behavior.
- [ ] Implement worker, build plugin, manifest, real icons, metadata and install/update UI.
- [ ] Run tests/build, inspect emitted manifest/worker and headers, commit.

### Task 4: Isolated validation, review and deployment
Files: isolated compose override, focused real-data/PWA checks and `docs/pwa-deploy-and-rollback.md`.
- [ ] Complete verified backups of Git, prototype, config, local SQL and model/report volumes.
- [ ] Run baseline and final backend/frontend checks and an isolated real-data stack; no test database may be the original application database.
- [ ] Browser-check guest/member/admin, onboarding, install metadata, offline shell, updates, follow state, mobile widths, dark mode and charts.
- [ ] Obtain one fresh whole-branch review per executing-plans; fix material findings, record evidence.
- [ ] Deploy isolated HTTPS preview when credentials/host are available; otherwise report the exact external blocker after delivering the tested build, branch and rollback instructions.

## Self-review

Tasks cover the accepted prototype and the five review risks. Public data and authentication are one backend boundary; offline caching is isolated from business APIs. A database schema migration and push subscriptions are intentionally excluded by the spec.
