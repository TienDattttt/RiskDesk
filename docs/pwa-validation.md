# PWA validation — 2026-12-08

Branch: `codex/mobile-pwa`. Baseline: `5f45b2b3eab671d13487d01b3f9014e48835ccfd`.

## Frontend and installable build

- Original baseline: 40 passing unit tests.
- Current frontend: 47 passing unit tests, zero failures/skips. Covers safe internal return paths, real watchlist membership selection, service-worker bypass for APIs/Authorization/cross-origin/writes, offline shell fallback, explicit update consent and isolated Preview API configuration.
- TypeScript check and Vite production build passed. The build command also runs `scripts/check-pwa-build.mjs`.
- Manifest uses `standalone`, root scope/start URL, Vietnamese names and the approved RiskDesk branding. Opaque RGB icons verified at 180, 192 and 512 pixels, plus a padded maskable icon.
- All 55 resources in the generated worker exist in the final build and return HTTP 200 with the expected content type through the local preview server.
- A build verification caught CSS-only chunks removed by Vite after an earlier bundle hook. Worker generation now runs after normal bundle hooks; the build verification prevents deploying a broken precache list.
- Existing dark risk-badge text/background contrast: low 5.50:1, medium 7.02:1, high 5.70:1. Actual visual comfort and touch layouts still require device review.

## Real API environment

The isolated local database was initialized from the bundled public release, with 693 companies, 9,895 financial-feature rows and 8,984 score rows. It contains no copied production accounts or personal lists. Readiness confirms SQL, Redis, Vietnamese model and US bankruptcy model are available.

40 real-data API checks passed through the frontend preview proxy: public aggregate response, anonymous 401 boundaries, new member registration, member/admin 403 boundary, real company/market/chart data, two watchlist memberships, removal of the last membership, legacy member capabilities, ownership 404, admin read, no reset-token disclosure in staging, logout and revoked-session 401.

The selected SQL/Redis regression run covered public PWA, authentication, watchlists, alerts and reporting: 116 passed, with 11 failures caused by an incorrectly changed audit-test expectation (404 instead of the correct admin-denial status 403). The expectation was corrected without changing authorization code; those 11 cases plus three admin lifecycle/filter/boundary cases then passed (14/14). Together these runs cover 130 distinct passing backend cases. This is a focused regression selection, not the entire repository's backend suite.

## Independent review and recovery

One fresh whole-branch reviewer identified two Important issues: activation navigating to a missing authenticated route, and update protection missing CSV inputs outside forms. Both were corrected; updates now require explicit consent every time. No Critical authorization/cache issue was reported in that review.

The original checkout remains on `main` at the baseline commit, clean. The original public site returned HTTP 200 after local work. All five recovery backup checksums match. See [deployment and recovery instructions](pwa-deploy-and-rollback.md).

## Still required before release acceptance

No public PWA Preview URL has been issued yet. Vercel access has not been confirmed, and an isolated HTTPS backend origin must be connected before Preview can build. Preview builds explicitly reject a missing isolated API configuration or a matching production origin.

Browser/device acceptance is pending: local in-app browser access is unavailable in this chat, and native Windows browser control was stopped by browser policy. No claim is made that iPhone Safari, installation, keyboard/safe-area layout, touch interaction, offline installation or update interaction has been tested on a real device. Test 320/375/390/430 CSS-pixel widths, landscape and current supported iOS versions before acceptance. Existing responsive charts and their touch controls are reused, rather than substituting prototype chart images.
