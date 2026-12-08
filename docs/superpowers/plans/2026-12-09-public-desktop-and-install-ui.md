# Public desktop and small PWA fixes

**Goal:** Improve the signed-out desktop dashboard; keep the approved mobile design and signed-in desktop UI.
**Architecture:** A desktop-only public shell/overview consuming the existing public overview API and shared tokens/charts. Small mobile-only search CSS. A live, role-independent install-visibility hook based on display mode, navigator.standalone and supported browser; no installation flag in storage.
**Authority:** User's09/12 brief and the existing signed-in RiskDesk design system. No new visual world for mobile.

- [x] Public desktop: compact top navigation, short product context, strong login/signup, four real-data KPIs, trend/composition toggle, risk distribution and compact member tools.
- [x] PWA: correct search icon/input padding; align filter heights. Hide installation entry/instructions in standalone; supported-browser instructions only.
- [x] Unit coverage for browser/standalone rules; WebKit Safari/standalone UI checks for guest/member/admin, search geometry, public real data and signed-in desktop screenshot regression; provide before/after screenshots.
- [x] Build and deploy only codex/mobile-pwa Preview; verify manifest/SW/assets, document actual results and remaining physical-device checks.

Constraints: no backend/API/database/role/model/business changes; no main/Production mutations. Scope desktop CSS under the public shell and mobile search CSS under width900. Existing SMTP capture remains.

Verified:55 frontend tests,2 proxy tests, build/PWA gate;30 final Preview browser QA groups pass (WebKit UI, Chromium worker). Private desktop More screenshots pixel-identical in6 role/theme combinations. Production fingerprints/main unchanged. Details: `docs/public-desktop-pwa-ui-2026-12-09.md`. General integration CI is blocked by an unavailable pre-existing SQL image; no backend fix attempted.
