# Align mobile PWA with approved v4

**Goal:** Match the mobile visual authority at localhost:50421 using the existing React screens and real Staging APIs.
**Spec:** `../specs/2026-12-08-mobile-pwa-design.md`; approved v4 in the original checkout `.superpowers/brainstorm/mobile-preview/content/`.
**Architecture:** Mobile-only presentation components plus scoped responsive CSS. Reuse business state, API calls, ownership checks, charts and desktop views.

- [ ] Recreate shared mobile header, two-column metrics, green overview hero, quick actions, account/tools groups, onboarding and installation layout.
- [ ] Match account forms and company directory rows; preserve existing filters, comparison, follow actions, real API errors and all other screens.
- [ ] Verify build/unit tests and WebKit guest/member routes, light/dark, narrow/wide/landscape viewports; inspect bounded visual comparisons against v4.
- [ ] Review changes, deploy Preview only, update Stage CORS for its exact URL, publish only that Preview URL, validate live assets and hand off.

Constraints: no backend business/auth/model changes, no demo values, no prototype inspector, no main/Production mutation. Capture Production fingerprints before/after; Staging-only account fixtures where needed. Do not claim iPhone hardware verification.
