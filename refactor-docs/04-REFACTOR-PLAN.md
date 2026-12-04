# 04 — Kế hoạch Refactor theo Giai đoạn (`REFACTOR PLAN`)

> **For agentic workers:** Bắt buộc tuân thủ [`06-AGENT-ORCHESTRATION-PROTOCOL.md`](./06-AGENT-ORCHESTRATION-PROTOCOL.md) và [`07-VERIFICATION-AND-ANTI-FAKE-GATES.md`](./07-VERIFICATION-AND-ANTI-FAKE-GATES.md). Không bắt đầu Phase sau khi Phase trước chưa vượt qua toàn bộ cổng kiểm chứng thực (`GATE-01`..`GATE-10`).

**Goal:** Sửa triệt để toàn bộ 11 lỗi P1 + 14 lỗi P2 đã kiểm chứng, xây dựng kiến trúc **Production Dual-Workbench** sạch cho cả hai bài toán (**Workbench 1:** Kiệt quệ Tài chính HOSE/HNX + Altman Z″ + Nghị định 155/2020; **Workbench 2:** Dự báo Phá sản Doanh nghiệp Mỹ vận hành chính thức ở Production với Multi-Family Registry, mô hình tỷ số bất biến quy mô v2, Altman Z 1968, CSV batch, lịch sử phân tích & xuất PDF), và thiết lập hệ thống kiểm thử chống pass ảo / chống mock.

**Architecture:** Giữ nguyên nền tảng FastAPI + SQL Server 2022 + Redis + Celery + React/Vite; chuẩn hóa dữ liệu điểm HOSE/HNX về một nguồn sự thật duy nhất (`active production` của `model_family='vn_distress'` + `score_revisions` + `run_purpose = production | shadow`), tách sạch tổ chức tài chính khỏi peer/size-bucket, nâng cấp `model_versions` hỗ trợ đa họ (`'vn_distress' | 'us_bankruptcy'`) + bảng riêng `bankruptcy_assessments` cho Workbench US Bankruptcy ở Production, và tái huấn luyện cả 2 mô hình v2/v3 sạch (VN EBIT VAS 2 giai đoạn & US Ratio-based bất biến quy mô).

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy 2, Alembic, SQL Server 2022 (ODBC 18), Redis, Celery, scikit-learn 1.7.2, SHAP, ReportLab, openpyxl, PyArrow, Node.js 24, React, TypeScript, Vite, Playwright.

**Spec:** [`03-SPEC.md`](./03-SPEC.md) · **ADRs:** [`02-DOMAIN-RESEARCH-AND-ADR.md`](./02-DOMAIN-RESEARCH-AND-ADR.md)

---

## 1. Sơ đồ 6 Phase & Đường găng phụ thuộc (Dependency DAG)

```mermaid
flowchart TD
    P0["Phase 0: Test Harness & Anti-Fake-Pass Baseline (T-001..T-003)"]
    P1["Phase 1: Security, Config Fail-Closed & User Lifecycle (T-004..T-008)"]
    P2["Phase 2: DB Schema, Model Governance, Batch/Alert & Split-Brain Fix (T-009..T-013)"]
    P3["Phase 3: Finance/Accounting Integrity, Peer/Altman, PDF & UX Fixes (T-014..T-018)"]
    P4["Phase 4: US Bankruptcy Production Workbench — Registry, Altman Z 1968, Batch, History & PDF (T-019..T-020)"]
    P5["Phase 5: HOSE/HNX v3 Clean ML Pipeline & Scale-Invariant US Bankruptcy v2 Promotion + Full E2E Sign-Off (T-021..T-024)"]

    P0 --> P1
    P0 --> P2
    P1 --> P3
    P2 --> P3
    P1 --> P4
    P3 --> P5
    P4 --> P5
```

### Tóm tắt Mục tiêu & Cổng thoát từng Phase

| Phase | Tasks | Phạm vi chính | Cổng thoát (Exit Gate) |
|---|---|---|---|
| **Phase 0** | `T-001`..`T-003` | Sửa hạ tầng test trước khi chạm app code: bỏ cứng `/workspace/...`, bỏ silent skip, thêm `pyarrow` vào `[test]`, ghim dependency E2E không cài sống từ PyPI, thiết lập harness Playwright & SQL Server thật không skip. | `unittest` 0 skip trên cả Windows & Linux; `pytest` trong container 0 skip; CI fail nếu bất kỳ suite nào có `skipped > 0`. |
| **Phase 1** | `T-004`..`T-008` | Sửa `SEC-001` (`ENV`/`APP_ENV`), `SEC-002` (rate limit Redis + batch cap 200 + Nginx headers), `SEC-003`/`DEF-03`/`DEC-004` (password policy, nút Deactivate UI, Reactivate API, Logout/Change-Password), `SEC-004` (SHA-256 bắt buộc + khử TOCTOU), `SEC-005`/`SEC-006`/`SEC-007` (Audit đầy đủ, ẩn Pydantic leak, lowercase login). | Toàn bộ test bảo mật thật (không override Auth/DB/Redis) pass; kiểm chứng `APP_ENV=production` fail-closed. |
| **Phase 2** | `T-009`..`T-013` | Migration `0008` (`model_versions.model_family` + filtered unique index `(model_family, stage) WHERE stage='production'`, `artifact_sha256 NOT NULL`, `scores.run_purpose`, `scores.current_interest_shortfall`, `score_revisions`, `bankruptcy_assessments`, secondary indexes `scores`/`alerts`/`audit_logs`/`reports`); sửa `ARCH-001` (rollback ping-pong độc lập từng `model_family`), `ARCH-002` (Beat `overwrite=False` + idempotent alerts + `score_revisions`), `ARCH-003` (canonical production model across all 8 modules + Redis UTF-8 cache invalidation + bỏ lock qua SQL I/O + `/ready` tách 2 họ model), sửa `DEF-06`/`DEF-07`/`BL-03`. | Test tích hợp SQL Server + Redis + Celery thật chứng minh: 3-version rollback về `v1` thành công; 4 lần chạy batch tạo đúng 1 alert; sau rollback 100% màn hình trả `v1`; không thể promote/batch chéo `vn_distress` và `us_bankruptcy`. |
| **Phase 3** | `T-014`..`T-018` | Sửa `FIN-001` (parser số nghiêm ngặt dùng chung), `FIN-002` + `RD-003` (cô lập tổ chức tài chính khỏi peer/size-bucket/screening + `fiscal_exchange()` + `ineligible_entity`), `FIN-003` + `FIN-004` (peer median + Altman Z″ gồm NCI + cờ Nghị định 155/2020), `RD-002` + `MR-002` + `BL-01`/`BL-02`/`BL-07` (PDF provenance + sửa test đảo ngược `test_reporting.py:81` + lọc/dịch `missingindicator_*` + bỏ `%` cho score chưa hiệu chuẩn + SHAP web parity), `INV-14`/`INV-15` (read-only Watchlist GET + `ack-view`, `users/assignable`, link `?year=`, Analytics 2-way divergence, Reports metadata + `file_available`, cảnh báo hết phiên JWT). | Kiểm chứng lại trên dữ liệu parquet HOSE/HNX thật: 0 ngân hàng trong peer phi tài chính, PDF có version/threshold/UTC, 0 chuỗi thô `missingindicator_*`, Playwright pass toàn bộ luồng analyst. |
| **Phase 4** | `T-019`..`T-020` | Nâng cấp **US Bankruptcy thành Workbench Production đầy đủ (bật mặc định ở Production)**: tích hợp vào `model_versions(model_family='us_bankruptcy')`, tách nhóm sidebar `Dự báo phá sản (US)`, gỡ `Việt Nam · thử nghiệm` (khóa `market="US"` + link chuyển nhanh sang BCTC VN), thực thi `nonnegative` + accounting bounds + dynamic `report_year`, thêm **Altman Z (1968)**, **CSV Batch (≤ 200 hồ sơ)**, lưu/xóa **lịch sử `bankruptcy_assessments`**, xuất **PDF báo cáo US Bankruptcy**, typed OpenAPI schemas, hiển thị trung thực song song `unseen_companies`, sửa `encoding='utf-8'` + log lỗi 503. | Trên `APP_ENV=production`: Workbench US Bankruptcy hoạt động đầy đủ cho end-user (nhập tay + CSV batch + lịch sử + PDF + Altman Z 1968), từ chối `X10 < 0` / `market="VN"` với `422`, công bố rõ metric `unseen_companies`, lỗi model US không ảnh hưởng VN Distress. |
| **Phase 5** | `T-021`..`T-024` | **(a)** Đồng bộ lineage `release/runtime/` & lưu đủ `baseline_delta_F2`/conditional metrics (`T-021`); **(b)** Huấn luyện & thẩm định pipeline HOSE/HNX v3 (EBIT chuẩn VAS `PBT + Interest`, tách Stage 1 Onset EWS + Stage 2 Continuation, đối chứng baseline & calibration, `T-022`); **(c)** Huấn luyện & thẩm định **US Bankruptcy Ratio-based v2** bất biến quy mô (`predict(k*X)==predict(X)`) + tối ưu `unseen_companies` + đối chứng Altman Z 1968 + đăng ký vào `model_versions(model_family='us_bankruptcy')` sẵn sàng promote Production (`T-023`); **(d)** Chạy toàn stack real-data E2E + Playwright + audit regression tổng thể (`T-024`). | Báo cáo định lượng thật từ artifact (không hứa hẹn trước); 100% suite backend + frontend + research + Playwright + real-data E2E pass với **0 skips, 0 mocks trên đường tích hợp**. |

---

## 2. Bản đồ Tệp dự kiến Tạo mới & Sửa đổi (File Map)

### Backend (`backend/`)
- **Migrations:**
  - Create: `backend/alembic/versions/0008_governance_indexes_and_history.py`
- **Core & Auth:**
  - Modify: `backend/app/core/config.py`, `backend/app/core/security.py`, `backend/app/core/logging.py`, `backend/app/core/rate_limit.py` (Create), `backend/app/main.py`, `backend/app/api/deps.py`, `backend/app/api/router.py`
  - Modify: `backend/app/modules/auth/{router,schemas,service}.py`, `backend/app/modules/users/{schemas,service,router}.py` (Create `users/router.py` cho `/users/assignable`)
  - Modify: `backend/app/modules/audit/middleware.py`
- **Model Registry, Workers & DB Import:**
  - Modify: `backend/app/modules/model_versions/{models,registry,runtime}.py`
  - Modify: `backend/app/modules/scores/models.py` (thêm `ScoreRevision`, `run_purpose`, `current_interest_shortfall`)
  - Modify: `backend/app/modules/admin/{router,schemas,service}.py`
  - Modify: `backend/app/workers/{celery_app,scoring,alerts}.py`
  - Modify: `backend/app/db/{load_universe,install_release}.py`, `backend/scripts/register_model.py`
- **Finance, Analytics, Monitoring & Reporting:**
  - Modify: `backend/app/modules/inference/{loader,service,statements,schemas,router,explanations}.py`
  - Modify: `backend/app/modules/analytics/{altman,schemas,service,regulatory.py}` (Create `regulatory.py` cho Nghị định 155/2020)
  - Modify: `backend/app/modules/portfolio/service.py`
  - Modify: `backend/app/modules/companies/{schemas,service}.py`
  - Modify: `backend/app/modules/screening/{service,router}.py`
  - Modify: `backend/app/modules/watchlist/{router,schemas,service}.py`
  - Modify: `backend/app/modules/alerts/{models,schemas,service,evaluator,router}.py`
  - Modify: `backend/app/modules/reporting/{pdf,excel,schemas,service,router}.py`
- **Bankruptcy Production Workbench:**
  - Create: `backend/app/modules/bankruptcy/{models,altman_us}.py`
  - Modify: `backend/app/modules/bankruptcy/{schemas,service,router}.py`, `backend/app/modules/reporting/{pdf,service,router}.py` (thêm xuất PDF `report_type='bankruptcy'`)
- **Config / Packaging / Tests:**
  - Modify: `backend/pyproject.toml`, `compose.yaml`, `compose.override.yaml`, `.env.example`, `.env.production.example`, `frontend/nginx.conf`, `.github/workflows/ci.yml`
  - Modify / Create tests: `backend/tests/modules/test_reporting.py`, `test_portfolio.py`, `test_alerts.py`, `test_admin.py`, `test_analytics.py`, `test_background_release.py`, `test_bankruptcy.py` (Create), `test_security_guards.py` (Create), `backend/tests/db/test_load_universe.py`, `test_install_release.py` (Create), `backend/tests/real_data_e2e.py`, `backend/tests/run-real-data-e2e.ps1`

### Frontend (`frontend/`)
- Create: `frontend/src/lib/number-input.ts`, `frontend/e2e/*.spec.ts` (Playwright), `frontend/playwright.config.ts`
- Modify: `frontend/src/App.tsx`, `frontend/src/lib/{format,risk,statement-import,bankruptcy-input,api,generated-api}.ts`, `frontend/src/lib/session.tsx`
- Modify: `frontend/src/components/{scoring-result,statement-scoring,risk-factors,bankruptcy-charts}.tsx`
- Modify: `frontend/src/pages/{admin,alerts,analytics,bankruptcy,companies,company-profile,compare,dashboard,reports,scoring,screening,watchlists}.tsx`
- Modify / Create unit tests: `frontend/tests/*.test.mjs`

### Research & ML (`research/`)
- Modify: `research/bankruptcy/tests/test_runtime.py`, `research/bankruptcy/tests/test_training.py`
- Create (Phase 5): `research/distress_v3/{features,labels,train,evaluate,tests/}.py`, `research/bankruptcy/train_ratios.py`, `research/bankruptcy/tests/test_ratios.py`

---

## 3. Review Focus — 6 Điểm Mù Nguy hiểm Nhất Cần Test Khóa Chặt

*(Theo chuẩn `writing-plans`: đây là 6 lớp đầu vào / trạng thái biên mà đặc tả ngụ ý nhưng Coding Agent rất dễ bỏ sót khi viết test; mỗi mục phải được ghim thành test cụ thể ở task tương ứng trong `05-TASKS.md`.)*

1. **Chuyển đổi tiền tệ/dấu chấm thập phân biên (`"0.500"`, `"(1.50)"`, `"1.500,25"`, `"1.500.00"`):** Phải bị từ chối rõ ràng trên cả form nhập tay lẫn CSV import; không bao giờ nhân 1.000x âm thầm (`T-014`).
2. **Nâng cấp DB đang chạy (`0007 → 0008`) có sẵn dữ liệu lịch sử & hàng `artifact_sha256 IS NULL` hoặc nhiều bản ghi `scores` trùng `(company_id, fiscal_year)` khác `model_version`:** Migration không được fail trên DB đã có dữ liệu; phải backfill an toàn trước khi bật `NOT NULL` & filtered unique index (`T-009`).
3. **Chuỗi sự kiện đa bước `Promote v1 → Score → Promote v2 → Score → Rollback v2 → v1 → Rollback v1` & `Staging Batch` xen giữa:** Phải kiểm chứng đồng thời cả 8 endpoint đọc (`Portfolio`, `Analytics`, `Companies`, `Screening`, `Watchlist`, `Alerts`, `PDF`, `Excel`) và xác nhận Redis cache không trả dữ liệu cũ của `v2` (`T-010`, `T-012`).
4. **Hết năm dương lịch / Múi giờ UTC vs Asia/Ho_Chi_Minh trong quá trình container chạy liên tục:** `BankruptcyRequest.report_year` và `StatementScoringRequest` phải gọi `date.today().year` tại runtime (không đóng băng lúc import), và `PDF` phải hiển thị timestamp UTC nhất quán (`T-016`, `T-019`).
5. **Tác động dây chuyền khi xóa Watchlist hoặc xóa AlertRule hoặc vô hiệu hóa User đang được giao việc (`assigned_to`):** Xóa watchlist phải tắt rule liên quan; xóa rule vẫn cho phép assign alert cũ; vô hiệu hóa user lập tức từ chối JWT cũ trong request kế tiếp ngay cả trước khi hết 15 phút (`T-006`, `T-011`, `T-017`).
6. **Doanh nghiệp phi tài chính có lợi ích cổ đông không kiểm soát tách riêng + nợ gần 0 + thiếu chỉ tiêu tùy chọn + ngoại lai biên lợi nhuận `+80.000%`:** Kiểm tra Altman Z″ không đảo vùng sai, không bùng nổ trên biểu đồ, peer median ổn định, và doanh nghiệp ngành Ngân hàng/Chứng khoán/Bảo hiểm bị loại hoàn toàn khỏi size-bucket (`T-015`).

---

## 4. Chiến lược Rollback an toàn khi Thực thi Refactor

- Mỗi Task `T-xxx` kết thúc bằng **1 commit nguyên tử** sau khi Orchestrator ra quyết định `ACCEPT`.
- Migration `0008` bắt buộc có hàm `downgrade()` đầy đủ và được test vòng tròn `upgrade head → downgrade -1 → upgrade head` trên SQL Server 2022 thật (`T-009`).
- Artifact ML v3 (`T-022`) và US Ratio Benchmark (`T-023`) được đăng ký ở stage **`staging`** / thư mục phiên bản mới riêng biệt — **không bao giờ ghi đè** `release/runtime/` hay `release/bankruptcy/` cũ cho tới khi vượt qua cổng thẩm định định lượng và được Human Owner duyệt promote.
