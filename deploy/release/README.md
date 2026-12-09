# Release controls — RiskDesk One Web / Multi-device PWA

Official origin: https://riskdesk-drab.vercel.app. Source base: e9dd347. No UI redesign, new business schema, password rehash, data import, or model promotion.

## Production SMTP

The existing Production sender uses resend.dev (testing domain), so it cannot deliver to arbitrary registered users. The candidate supports Gmail RiskDesk with a NEW Production App Password. Create it with configure_smtp_secret.py; credentials stay outside Git/artifacts. On Linux use UID 10001, mode 0400, private parent; never copy the Staging key. SMTP_PASSWORD_FILE and nonempty SMTP_PASSWORD are mutually exclusive; Production SMTP requires TLS.

Production OTP delivery uses atomic Redis counters, reusing Staging limits: 5/recipient/hour, 10/recipient/day, 40/global/hour, 200/global/day. Reset/change share the recipient budget. Reserve before SMTP, never refund uncertain delivery, fail closed on Redis errors. Keys use HMAC and an environment namespace. Keep Redis AOF/noeviction enabled and preserve its volume; application rollback does not reset these counters or revoked sessions. Same Gmail account still shares provider quota across environments, despite separate credentials/counters.

## Upgrade only after approval

1. Freeze the reviewed SHA; require successful CI at that SHA. Record the old backend/worker/beat image IDs, Vercel deployment ID, config versions, model/report hashes and current schema. Preserve a recoverable SQL image, not only a deleted registry tag.
2. Configure GitHub environment `production` with required reviewers, protect main, and validate the pinned SSH known-hosts secret. PRODUCTION_RELEASE_ENABLED defaults closed. Configure RELEASE_* values in a private /opt/riskdesk/release-production.env; do not overwrite the old .env.lightsail. Mount the separately provisioned SMTP secret.
3. Verify a fresh approved COPY_ONLY/CHECKSUM backup, restored-clone reconciliation and runtime-file backup. The rehearsal DB must be new; never use restore.sh against Production. The candidate targets schema 0009 and upgrade.sh rejects other revisions. No Production migration is included.
4. User approves merge and the separate release operation. Workflow has no push trigger. frontend/vercel.json disables Git-triggered main deployments as well; Preview branches remain enabled. Verify this on the Vercel project before the merge. See https://vercel.com/docs/project-configuration/git-configuration.
5. Use a short coordinated window: operator freezes writes and drains running tasks, records queue state and rollback targets. These are explicit operator preconditions, not automatic features of this package. Submit manual workflow with the exact main SHA and verified backup/drain acknowledgements. Build first, then api/worker with --no-deps --no-build --pull never. No db-init, release-init, seed, schema upgrade, SQL/Redis recreation, model promotion or pruning. Hard readiness failure blocks frontend promotion.
6. Deploy matching frontend to the existing Vercel project/domain. Use Production API https://api-52-77-1-54.sslip.io; never a Preview proxy or Staging tunnel. CORS must include only intended official origins. Signup is explicitly enabled as in accepted Staging; new accounts are analysts, existing viewers/analysts are members.
7. Keep beat stopped/writes frozen until official-origin smoke passes: old accounts, roles, owner separation, VN/US, reports, real OTP and installed PWA. Resume exactly one beat and open writes manually after sign-off. Observe errors/email/queue/resource usage. A failed workflow does not automatically unfreeze traffic.

## Rollback

Serve the paired legacy frontend artifact, including retire-worker.js as /sw.js (no-store) and rollback-cleanup.js referenced by index.html. Retirement claims clients, unregisters the worker and clears only riskdesk-shell-*; legacy post-load cleanup also removes caches recreated by an in-flight old fetch. Neither path clears sessions/drafts or reloads unsaved forms automatically. A planned navigation to legacy completes retirement; an empty residual cache alone is not a registered offline app.

Use rollback.sh with the saved old source/env and immutable local image ID; no schema downgrade, reseed, database restore or Redis reset. Preserve post-release accounts, passwords, watchlists, reports, alerts and audit. A confirmed data incident needs a separately approved restore/reconciliation of writes after the backup. Viewer permissions return to the older policy on legacy backend; legacy password flows lack OTP and are not an alternative production target.

## Rehearsal tools and limits

read_production.py is SELECT-only metadata/count inventory. backup-copy-only.sh requires a separate approval flag; it creates a new backup and does not prune existing files. archive_runtime_data.py copies only models/reports. restore_rehearsal.py refuses overwriting a DB; the explicit verification-resume flag only continues on the named isolated clone. check_clone_http.py uses synthetic accounts on that clone and compares every original row by digest. check_browsers.mjs blocks external requests and sends actual API operations through Docker to that clone, not mocked responses.

Browser tests cover Chromium desktop, WebKit iPhone profile and Chromium Android profile. They are not physical-device or same-origin HTTPS iPhone update acceptance. Reuse prior approved physical iPhone UI evidence; finish the remaining same-origin HTTPS update/rollback check before unconditional Production GO. Do not publish the restored Production clone to obtain such a test URL.

CI results, backups, clone credentials, OTP capture and generated artifacts stay in ignored results/ or outside this checkout. Freeze source via a local/remote codex/release-readiness branch; never merge main or deploy automatically during preparation.
