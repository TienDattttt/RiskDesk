# Final release validation

The JSON files named `final-uat-*` are historical milestones. Their original SHA and physical-device flags are preserved; they are not final release certification.

Accepted application candidate: `0a0b3f7d49f674e80b37e5f1e4c14b9ecf24405f` (renderer `83efe9b`, identical shipped UI). CI runs 48284749740 and 48304777276 passed frontend, backend 466, browser E2E 16 with zero skipped/flaky. Physical iPhone owner acceptance is explicitly recorded in this chat: new UI A, B update, rollback A, reopening with session/FPT preserved, offline/reconnect. Android profile is emulation, not physical Android acceptance. Separate isolated clone checks: HTTP/data/rollback 41 and browser/PWA 37. Gmail accepted two authorized real OTP emails and the recipient confirmed both.

The safety-only revision hardens operator helpers, Preview-origin validation and workflow/tool configuration. It does not change screens, authentication/OTP, role policy, models or business APIs. Earlier results are baseline evidence only. Require full CI, production build comparison, isolated guard/restore checks and exact-SHA artifacts for this revision. Never substitute earlier green CI for a later SHA.

Credentials: owner-reviewed read-only run 48300448055 verified Production Environment inputs, pinned SSH, Vercel, Gmail STARTTLS AUTH and rollback image/Compose. Temporary exception removed; main-only Production, required owner reviewer, prevent self-review, no admin bypass, release variable false. Six repository deploy secrets removed; Environment secrets retained. Vercel Git auto-deploy disconnected. GitGuardian rescan 148322291139 succeeded after individual proven false positives were classified; detector unchanged.

Backup at 2026-12-09T12:46:23Z passed COPY_ONLY/CHECKSUM/VERIFYONLY and new isolated restore/DBCC/schema/all-original-row and password-hash comparisons. Two models and four reports verified. Private proofs remain in `artifacts/final-release`; no database, row hashes, secrets or reports are committed. Schema/revision 0009 is compatible. No Production migration, init, import, reseed or restore is authorized.

Official URL: https://riskdesk-drab.vercel.app/. No merge or Production runtime change as of this safety revision. Remaining: exact-head CI/owner review, resulting-main-SHA CI/artifacts, fresh checkpoint after freeze/drain, coordinated cutover, synthetic-account smoke and monitoring. Rollback changes applications only and preserves SQL/Redis and generated data. No APK in this phase.
