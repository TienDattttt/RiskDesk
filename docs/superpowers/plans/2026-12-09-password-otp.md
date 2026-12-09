# Email password OTP implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans. Check each task with tests before completion.

**Goal:** Replace password recovery/change links with six-digit email OTP on isolated RiskDesk PWA Staging.

**Architecture:** Reuse FastAPI authentication, SQL user locks/auth_version, Redis, existing SMTP sink and React auth forms. Redis stores purpose-separated HMAC challenges and hashed one-use verification grants; no schema migration. Keep SMTP capture default. A manually armed, expiring Staging gateway can forward at most three approved OTP emails through dedicated Gmail using a read-only file secret.

**Tech Stack:** FastAPI/SQLAlchemy/Redis Lua, Python SMTP/STARTTLS, React/TypeScript, existing UI tokens and Playwright.

**Spec:** User request in this chat, 09/12/2026: OTP six digits, expiry300s, max5 wrong attempts, resend60s, account/purpose binding, no login OTP, no Production changes.

## Global constraints

- Only codex/mobile-pwa and isolated Staging/Preview. Never main/Production SMTP/database/accounts.
- No OTP/plain secret in API, logs, Git, frontend storage or queue persistence. Mail capture is private test-only delivery, not an external inbox.
- No changes to business UI, forecasts, algorithms, permissions or source data.
- Legacy password-reset token payloads cannot bypass OTP; invitation activation links remain separate.
- Real email default off, approved recipient only, max3 attempts per explicitly armed session, auto expiry and disable afterward.

## Review focus

- Concurrent verification/resend cannot reset attempt limits or reuse grants.
- Unknown/inactive emails produce equivalent responses/cooldown; background delivery avoids SMTP timing oracle.
- Password change grants require the correct authenticated account and current auth_version.
- SMTP failure/Redis failure must fail safely without publishing false authenticated success or leaking account existence.
- OTP/grants/current password never persist in browser storage, validation errors or audit payloads.

## API contract

Issue: POST /auth/forgot-password {email}; POST /auth/change-password/request-otp {current_password} with Bearer. Generic {message,challenge_id,expires_in:300,resend_after:60} for a new code; reused challenges return remaining expiry/cooldown.

Verify: POST /auth/password-reset/verify-otp or /auth/change-password/verify-otp {challenge_id,otp}; change requires Bearer. Returns {verification_token,expires_in:300}.

Finish: POST /auth/reset-password or /auth/change-password {verification_token,new_password}; change requires Bearer. Returns204 and increments auth_version, invalidating old sessions. Resend invokes issue again; credentials held only in component memory.

## Tasks

- [x] Backend tests RED: wrong/expired/replayed codes, five attempts,60s cooldown, concurrent verify/resend, unknown accounts, purpose/account mismatch, legacy-link rejection, old session revocation.
- [x] Backend Redis state and endpoints, restricted to password scope; keep normal login/registration/invitations unchanged.
- [x] OTP email template in Vietnamese with RiskDesk identity and secure TLS SMTP.
- [x] Frontend tests then OTP form, paste/autofill/numeric input, countdown/resend, responsive and accessible; keep rest of UI unchanged.
- [x] Remove admin reset-link bypass; guide users to OTP self-recovery without exposing tokens.
- [x] SMTP gateway tests, secure interactive secret entry, manual enable/status/disable, allowlist and durable budget3; default capture.
- [x] Validate isolated SQL/Redis/storage/containers before deploy. Run actual API/SQL/mail-capture/browser UAT, regenerate contract, update old auth tests.
- [x] Build/deploy separate Staging image and Vercel Preview. Verify no Production fingerprints/main changes.
- [x] Supervised Gmail UAT only after owner enters secret safely; never ask for secret in chat. Preserve pending state until owner supplies file. Restore capture after session.
- [x] Final evidence, known limits, install/OTP iPhone checklist; no Production release.

Evidence and remaining physical-device acceptance: `docs/password-otp-uat-2026-12-09.md`.
