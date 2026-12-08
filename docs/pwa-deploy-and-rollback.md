# RiskDesk PWA: preview and recovery

## Preserved starting point

- Original checkout: `F:\RiskDesk`, branch `main`, starting commit `5f45b2b3eab671d13487d01b3f9014e48835ccfd`.
- Annotated recovery tag: `riskdesk-before-pwa-2026-12-08`.
- PWA checkout: `C:\Users\hp\.codex\worktrees\mobile-pwa\RiskDesk`, branch `codex/mobile-pwa`.
- Independent backups: `C:\Users\hp\.codex\backups\RiskDesk\before-pwa-20261208-5f45b2b`.
- Backup directory contains verified Git bundle, SQL COPY_ONLY/CHECKSUM backup (RESTORE VERIFYONLY passed), model/report archives, prototype, private config, metadata and SHA256 checksums. Keep private config outside Git and deployment uploads.

## Safe preview

Use a Vercel **Preview deployment**, never `vercel --prod` and never push `main`. The frontend root remains `frontend`; Node 24 is recommended. `/sw.js` must be served without HTTP caching. Deploy the preview backend separately before connecting this frontend: it includes the new `/api/v1/public/overview` route and member authorization policy.

Set `VITE_PWA_PREVIEW_API_URL` in the Vercel **Preview** environment to the isolated HTTPS API origin. Preview builds fail if it is absent or equals `VITE_API_URL`'s production origin; they do not silently fall back to production. These URLs contain no secrets. Keep `VITE_API_URL` for the original production deployment. Backend exact CORS origins must include the resulting preview URL before acceptance testing.

Preview requires its own database, Redis queue/cache, JWT signing secret, report storage and model storage. Seed only the bundled public release; do not copy production accounts or personal watchlists into a public preview. Enable `ENABLE_SELF_REGISTRATION=true` explicitly. Set `APP_PUBLIC_URL` to the preview HTTPS origin and use exact CORS origins, or proxy all API calls through the preview origin. Do not reuse production SMTP credentials for test delivery unless expressly configured for a controlled test mailbox.

Test production readiness read-only before/after preview deployment. Do not run production deploy scripts against the preview: they use fixed production image tags. Resource sharing on the existing SQL *engine* is possible with a separately named database/login; never use the production database, credentials with cross-database write access, or migrations against it.

## Local verification environment

The original local app remains on port 8080. The isolated PWA API uses port 8001; the frontend preview uses 5183. Disposable schema tests use `riskdesk_pwa_schema_test`; the local real-data preview uses `riskdesk_pwa_workspace`. A dedicated Redis container is used, with DB1 for schema tests and DB0 for the local preview. Model/report volumes are `riskdesk-pwa-models` and `riskdesk-pwa-reports`.

## Recovery

No rollback is needed for the original site while only a preview is being changed. Continue using the original URL or original checkout. To inspect the baseline independently:

```powershell
git -C F:\RiskDesk worktree add --detach C:\Users\hp\.codex\worktrees\riskdesk-recovery\RiskDesk riskdesk-before-pwa-2026-12-08
```

If the original Git repository is lost, clone `RiskDesk-before-pwa.bundle` into a new directory and check out the recovery tag. Verify backup SHA256 checksums first. Do not overwrite an existing checkout or remove volumes as a rollback shortcut.

If a future production rollout needs rollback, redeploy the previous frontend **and backend** as a matched pair using scripts from the baseline tag. This branch adds no database migration and retains stored role values. A service worker from the newer release can keep a shell on an existing device: deploy a new worker version with the recovery build and use its explicit update flow. If necessary, remove and re-add the Home Screen app after clearing website data; unsaved drafts are lost when clearing data.

Restore SQL only if data recovery is actually required, first into a *new* database with distinct file paths. Never restore over the operating database without a reviewed recovery procedure. Restore model/report archives into separate volumes, validate readiness and account access, then switch traffic. The backup script's verification confirms backup readability, not a complete disaster-recovery drill.

## iPhone acceptance

Open the verified preview URL in Safari → Share → Add to Home Screen → open RiskDesk's icon. Confirm standalone mode, icon, introduction, public overview, login/register/reset, protected actions, member/admin boundaries, follow persistence, touch charts, keyboard, safe areas, dark mode, offline notice and explicit update. Check representative widths 320, 375, 390, 430 and landscape; dynamic content scrolls instead of assuming a fixed pixel height. Actual iPhone/Safari testing remains necessary; desktop emulation does not establish compatibility with every iOS version.
