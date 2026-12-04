# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary users are credit and equity analysts screening and monitoring corporate financial distress risk across companies listed on Vietnam's HOSE and HNX exchanges. The application also supports role-based accounts (`viewer`, `analyst`, `admin`) for viewing analyses, managing watchlists/alerts/reports, and administering users, batch scoring jobs, and model versions.

## Product Purpose

RiskDesk analyzes corporate financial statements and screens financial distress risk for HOSE and HNX listed companies. Analysts use it to monitor market-wide risk trends, inspect individual company financials and peer comparisons, filter companies with saved screening rules, score custom two-year non-financial statements, manage watchlists and alert rules, and generate CSV, Excel, or PDF reports. It also includes an isolated research screen for US corporate bankruptcy prediction.

## Positioning

Explainable machine-learning distress scoring grounded in audited HOSE/HNX financial statements with strict model-risk transparency—explicitly surfacing contributing factors, thresholds, retrospective accounting-proxy boundaries, and evaluation caveats—paired with a separate, clearly demarcated US bankruptcy research module.

## Operating Context

- Authenticated web workspace organized into four functional areas:
  - **HOSE/HNX Financial Distress**: Overview (`/`), Market Analytics (`/analytics`, including Altman Z″ reference comparison), Companies directory and profiles (`/companies`, `/companies/:ticker`), Screening (`/screening`), Compare up to 4 companies (`/compare`), and Statement Scoring (`/scoring`, supporting manual entry, CSV template import, or ratio form/JSON for two consecutive fiscal years).
  - **US Bankruptcy Research**: Standalone research screen (`/bankruptcy`) for single-year X1–X18 input under the `dataset_native` contract.
  - **Monitoring & Reporting**: Watchlists (`/watchlists`), Alerts (`/alerts`), and Reports (`/reports`).
  - **System Administration**: Admin console (`/admin`) for accounts, audit logs, model registry versions, and batch scoring jobs.
- Common analyst artifacts and workflows include VND financial statements, CSV/Excel/PDF exports, saved screening filters, and shareable comparison URLs.

## Capabilities and Constraints

- **Language and formatting**: Interface copy, labels, error messages, and financial terminology must stay in Vietnamese, following Vietnamese accounting terms and local number formatting (dot thousands separator, comma decimal separator; VND amounts for HOSE/HNX).
- **HOSE/HNX model boundary**: Distress scores are retrospective accounting-proxy signals produced by a versioned runtime artifact, not forward-looking default probabilities or investment advice.
- **US bankruptcy research boundary**: `#/bankruptcy` runs an independent research model with `input_unit: dataset_native` (X1–X18). It does not convert VND/USD automatically, does not accept CSV uploads, does not persist profile history, outputs an uncalibrated 0–1 score, and is not a 12-month forecast from entry date.
- **Role and environment boundaries**: Permissions are enforced by role (`viewer`, `analyst`, `admin`). Self-registration is available only in development/test environments; staging and production require admin provisioning.
- **Undecided product facts**: Commercial licensing, external production SLA, and multi-language localization are not established; do not assume or invent them.

## Brand Commitments

- **Product name**: RiskDesk (*Phân tích doanh nghiệp*).
- **Language & voice**: Strictly Vietnamese UI using clear, precise financial and accounting terminology appropriate for credit and equity analysts.

## Evidence on Hand

- **HOSE/HNX dataset snapshot**: `data/raw/a86d37d960c74890d39299d3e400802f832cc789/README.md` — 693 companies, 9,895 reporting periods (2006–2025), and 8,984 historical scores; annual report index referenced from Zenodo (`10.5281/zenodo.20949551`).
- **Runtime model metadata and evaluation limitations**: `release/runtime/run_summary.json`.
- **US bankruptcy research documentation and contract**: `docs/bankruptcy/README.md` and `release/bankruptcy/`.
- **Product and frontend workflow docs**: `README.md`, `frontend/README.md`, and `backend/README.md`.
- **Absences not to fabricate**: No customer testimonials, commercial client logos, pricing plans, live brokerage feeds, or regulatory endorsements exist; future work must not invent them.

## Product Principles

1. **Explainable over black-box**: Always pair distress or bankruptcy scores with thresholds, contributing ratios/factors, and verifiable underlying statement figures.
2. **Model-risk honesty first**: Keep retrospective accounting-proxy limits and research-only caveats explicit so signals are never mistaken for guaranteed default probabilities or investment advice.
3. **Native Vietnamese analyst workflow**: Preserve accurate Vietnamese financial terminology, VND reporting conventions, and fast screening-to-comparison-to-report paths.
4. **Strict domain separation**: Keep the HOSE/HNX production distress workflow clearly separated from the `dataset_native` US bankruptcy research screen.

## Accessibility & Inclusion

- Existing interactive capabilities to preserve: light and dark appearance toggle, keyboard shortcuts (`Ctrl+K` / `⌘K` company search, `Ctrl+B` / `⌘B` sidebar toggle), skip-to-main-content link, arrow-key and touch navigation on time-series charts, tabular/text alternatives paired with charts, and respect for `prefers-reduced-motion`. No separate formal WCAG compliance standard has been established beyond these existing commitments.
