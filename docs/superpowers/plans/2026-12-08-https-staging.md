# HTTPS Staging PWA — approved scope

Use codex/mobile-pwa, no main merge/push or production deploy. Reuse existing runtime and SQL engine, creating only a new named database/logins. New limited app principal must fail production DB access. A fixed SQL gateway is the only new service on the existing SQL network; API/worker/Redis/SMTP stay on a separate bridge. New project, unique image tag, volumes, JWT secret, SMTP capture and resource caps. Never copy production users or SMTP credentials.

Steps: read-only capacity/credential inventory; build staging-only image; create and prove isolation/SQL permissions before API publication; seed bundled release; start limited services and temporary free HTTPS tunnel without touching production Caddy; deploy Vercel Preview only using existing CI credentials if available; set exact CORS/frontend URL; smoke API/account/ownership/business/PWA resources and preserve rollback instructions. Capture SMTP is private and never delivers real email; real-mail delivery remains explicitly unverified. Temporary tunnel URL has no SLA and changes on recreation.

Stop if isolation cannot be proved or paid resources are required. No costs approved. Fresh review of deployment configuration before publication. Public HTTPS/iPhone installation is only claimed after real URLs are verified; desktop checks do not establish physical iPhone acceptance.
