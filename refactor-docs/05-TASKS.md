# 05 — Backlog 24 Task Nguyên tử (`T-001`..`T-024`)

> **Quy tắc bắt buộc cho Coding Agent & Orchestrator:**
> 1. Thực thi **tuần tự theo DAG phụ thuộc** (chỉ chạy song song các task không chung file trong `Files:` và đã thỏa `Depends on`).
> 2. Mỗi task **bắt buộc** theo đúng trình tự `RED (viết test thất bại thật) → GREEN (viết mã tối thiểu làm test pass) → VERIFY (chạy đủ lệnh kiểm chứng thật không skip, không mock) → REVIEW DEBATE → ORCHESTRATOR ACCEPT`.
> 3. **Cấm tuyệt đối** sửa file ngoài danh sách `Files:` của task đang làm. Nếu phát hiện cần sửa file ngoài phạm vi, dừng lại và gửi `SCOPE_CHANGE_REQUEST` cho Orchestrator.

---

## PHASE 0 — Hạ tầng Test Chống Pass Ảo & Chống Skip

### `T-001` — Xóa cứng `/workspace/...` và khử Silent Partial Skip trong `research/bankruptcy/tests/`
- **Implements:** `INV-20`, `QA-001`, `QA-007` · **Depends on:** None
- **Files:**
  - Modify: `research/bankruptcy/tests/test_runtime.py`
  - Modify: `research/bankruptcy/tests/test_training.py`
  - Modify: `backend/tests/run-real-data-e2e.ps1`
- **Interfaces:**
  - `REPO_ROOT = Path(__file__).resolve().parents[3]`
  - `RELEASE_ROOT = REPO_ROOT / "release" / "bankruptcy"`
- **RED (Viết/Sửa test fail trước):**
  - Xóa điều kiện `if not (root/'manifest.json').exists(): self.skipTest(...)` và nhánh `if (root/'manifest.json').exists():` im lặng ở `test_runtime.py:26-27,54-65,69-70`; thay bằng `self.assertTrue((RELEASE_ROOT / 'manifest.json').is_file())`.
  - Bổ sung test trong `test_training.py` gọi `train()` trên một synthetic panel CSV (≥ 30 công ty qua 2000–2018 có đủ 2 lớp) kiểm tra temporal embargo, tạo đủ 6 file trong `manifest.json` và checksum hợp lệ.
  - Cập nhật `run-real-data-e2e.ps1:54` để fail nếu `unittest` output có `skipped=` hoặc exit code ≠ 0.
- **VERIFY:**
  - Chạy cục bộ trên Windows: `$env:PYTHONPATH="backend"; .\backend\.venv\Scripts\python.exe -m unittest discover -s research/bankruptcy/tests -v`
  - **Expected:** 0 failed, **0 skipped** (không chứa chữ `skipped`).

### `T-002` — Đóng gói đủ `[test]` (`pyarrow`), gỡ Live PyPI & Khóa Zero-Skip CI
- **Implements:** `INV-20`, `GC-01`, `QA-003`, `QA-008` · **Depends on:** `T-001`
- **Files:**
  - Modify: `backend/pyproject.toml`
  - Modify: `backend/tests/docker-compose.real-data.yml`
  - Modify: `backend/tests/run-real-data-e2e.ps1`
  - Modify: `.github/workflows/ci.yml`
  - Modify: `backend/tests/test_migrations.py`
- **Interfaces:** `backend/pyproject.toml` `[project.optional-dependencies].test` bao gồm `pyarrow`.
- **RED → GREEN:**
  - Thêm `pyarrow` vào `[test]` trong `backend/pyproject.toml` để `backend/tests/db/test_load_universe.py:15` không bị skip.
  - Thay `test_migrations.py` (hiện test thư mục rỗng vô nghĩa) bằng kiểm tra biên dịch offline SQL đầy đủ cho toàn bộ `backend/alembic/versions/0001..head` và kiểm tra không có nhiều head (`heads == 1`).
  - Trong `docker-compose.real-data.yml` / `run-real-data-e2e.ps1`: cài đặt test deps từ wheel/constraints đã ghim thay vì `pip install` không khóa bản từ PyPI sống; tránh chạy container test bằng `root` nếu không cần thiết.
  - Thêm bước chạy `research/bankruptcy/tests` (0 skipped) vào `.github/workflows/ci.yml`.
- **VERIFY:**
  - `pytest backend/tests/test_migrations.py backend/tests/db/test_load_universe.py -ra` → 0 skipped (sau khi cài `[test]`).

### `T-003` — Khởi tạo Harness Playwright Browser E2E cho Frontend
- **Implements:** `INV-20`, `GC-03`, `QA-008` · **Depends on:** `T-001`
- **Files:**
  - Create: `frontend/playwright.config.ts`
  - Create: `frontend/e2e/smoke.spec.ts`
  - Modify: `frontend/package.json`
  - Modify: `.github/workflows/ci.yml`
- **Interfaces:** `npm run test:e2e` chạy Playwright chống vào stack thật (`PLAYWRIGHT_BASE_URL`, mặc định `http://127.0.0.1:8080`).
- **RED → GREEN:**
  - Cài `@playwright/test`, viết `smoke.spec.ts` kiểm tra đăng nhập thật (không mock API!), mở Dashboard, mở Company Profile (`FPT`), kiểm tra console errors = 0 và HTTP ≥ 500 = 0.
- **VERIFY:**
  - `cd frontend && npm test && npm run build` và `PLAYWRIGHT_BASE_URL=... npm run test:e2e` trên stack thật → PASS 100%, 0 skipped.

---

## PHASE 1 — Bảo mật, Fail-Closed Config & Vòng đời Tài khoản

### `T-004` — Sửa Fail-Open `APP_ENV`/`ENV` & Bảo vệ Docs ở Production
- **Implements:** `INV-01`, `SEC-001` · **Depends on:** `T-002`
- **Files:**
  - Modify: `backend/app/core/config.py`
  - Modify: `backend/app/main.py`
  - Modify: `.env.production.example`
  - Create: `backend/tests/test_security_guards.py`
- **Interfaces:**
  - `Settings.env`: `validation_alias=AliasChoices("ENV", "APP_ENV")`
  - `Settings.enable_api_docs: bool = False` (mặc định `True` chỉ khi `env in {"development", "test"}`)
- **RED → GREEN:**
  - Viết test chứng minh `Settings` nhận `APP_ENV=production` fail với `ValidationError` khi thiếu `DATABASE_URL`/`REDIS_URL` hoặc `JWT_SECRET < 32 bytes`, tắt `self_registration_enabled`, chặn `CORS_ORIGINS=["*"]`, và tắt `/docs` & `/openapi.json` (`404`) ở production.
  - Chạy test trên code cũ xác nhận FAIL (hiện `APP_ENV=production` rơi về `development`), sau đó sửa `config.py` & `main.py` và chạy lại PASS.
- **VERIFY:** `pytest backend/tests/test_security_guards.py -v` → 0 failed, 0 skipped.

### `T-005` — Rate Limiting Redis, Giới hạn Batch Inference 200 & Nginx Security Headers
- **Implements:** `INV-03`, `SEC-002` · **Depends on:** `T-004`
- **Files:**
  - Create: `backend/app/core/rate_limit.py`
  - Modify: `backend/app/modules/auth/router.py`
  - Modify: `backend/app/modules/inference/router.py`
  - Modify: `backend/app/modules/reporting/router.py`
  - Modify: `frontend/nginx.conf`
  - Modify: `backend/tests/test_security_guards.py`
- **Interfaces:**
  - `enforce_rate_limit(redis: Redis, key: str, limit: int, window_seconds: int) -> None` (trả `HTTPException(429, headers={"Retry-After": ...})`, fail-open có log warning chỉ khi Redis down không ảnh hưởng `/health`, hoặc cấu hình rõ).
  - `POST /api/v1/inference/predict/batch`: `requests: Annotated[list[ScoringRequest], Body(min_length=1, max_length=200)]`.
- **RED → GREEN:**
  - Viết integration test chạy trên **Redis thật** (không mock dict!): gọi `/auth/login` 11 lần liên tiếp → lần 11 trả `429` có `Retry-After`; gửi 201 phần tử tới `/inference/predict/batch` → `422`; kiểm tra cấu hình Nginx chứa đủ 4 security headers.
- **VERIFY:** `pytest backend/tests/test_security_guards.py -v` trên SQL Server + Redis thật → PASS, 0 skipped.

### `T-006` — Chính sách Mật khẩu 8+ Ký tự, Nút Vô hiệu hóa UI, Reactivate, Logout & Đổi Mật khẩu
- **Implements:** `INV-04`, `SEC-003`, `SEC-007`, `DEF-03`, `DEC-004` · **Depends on:** `T-004`
- **Files:**
  - Modify: `backend/app/modules/users/schemas.py`
  - Modify: `backend/app/modules/auth/{schemas,service,router}.py`
  - Modify: `backend/app/core/security.py`
  - Modify: `backend/app/api/deps.py`
  - Modify: `backend/app/modules/admin/{router,service}.py`
  - Modify: `frontend/src/pages/admin.tsx`
  - Modify: `frontend/src/App.tsx`
  - Modify: `frontend/src/lib/generated-api.ts`
  - Modify: `backend/tests/modules/auth/test_auth.py`
  - Modify: `backend/tests/modules/test_admin.py`
  - Create: `frontend/e2e/admin-users.spec.ts`
- **Interfaces:**
  - `POST /api/v1/auth/logout` → `204` (thêm `jti` vào Redis `auth:revoked:{jti}` TTL = thời gian còn lại tới `exp`).
  - `POST /api/v1/auth/change-password` body `{current_password, new_password}` → `204` (tăng `auth_version += 1`).
  - `POST /api/v1/admin/users/{id}/reactivate` → `200 UserSummary` (ghi `admin.user.reactivate`, tăng `auth_version`).
  - `PATCH /api/v1/admin/users/{id}` từ chối đổi role trên user đã vô hiệu hóa (`409`).
- **RED → GREEN:**
  - Test backend thật trên SQL Server + Redis: `POST /admin/users` với mật khẩu `"a"` hoặc `"        "` → `422`; login email chữ hoa `"ADMIN@..."` thành công; sau `POST /auth/logout` token cũ trả `401`; `DELETE /admin/users/{id}` rồi `reactivate` rồi kiểm tra audit; chặn `PATCH` role khi `is_active=False`.
  - Test Playwright `admin-users.spec.ts`: đăng nhập admin → tạo user → bấm nút `"Vô hiệu hóa"` trên UI → xác nhận trạng thái `"Đã vô hiệu hóa"` → user đó đăng nhập thất bại → bấm `"Kích hoạt lại"` → đăng nhập lại được.
- **VERIFY:** `pytest backend/tests/modules/auth/test_auth.py backend/tests/modules/test_admin.py -v` + Playwright `admin-users.spec.ts`.

### `T-007` — Bắt buộc SHA-256 Trước Mọi `joblib.load()` & Khử TOCTOU
- **Implements:** `INV-02`, `SEC-004` · **Depends on:** `T-004`
- **Files:**
  - Modify: `backend/app/modules/model_versions/registry.py`
  - Modify: `backend/app/modules/model_versions/runtime.py`
  - Modify: `backend/app/modules/inference/loader.py`
  - Modify: `backend/app/modules/bankruptcy/service.py`
  - Modify: `backend/app/main.py`
  - Modify: `backend/tests/test_security_guards.py`
- **Interfaces:**
  - `load_registered_model(version, settings)` từ chối ngay (`ModelArtifactError`) nếu `version.artifact_sha256` rỗng/`None`.
  - `activate_model` bootstrap đọc SHA-256 kỳ vọng từ `checksums.sha256` cùng thư mục `model_path` (hoặc env `MODEL_EXPECTED_SHA256`) và truyền vào `load_model(..., expected_sha256=...)`.
  - `bankruptcy.service.load_release(root)` mở `root / 'model.joblib'` **một lần**, tính `hashlib.file_digest(fh, 'sha256')`, kiểm tra khớp `manifest['model.joblib']`, `fh.seek(0)`, rồi mới `joblib.load(fh)`.
- **RED → GREEN:** Test giả mạo 1 byte của bootstrap `model.joblib` và test `ModelVersion(artifact_sha256=None)` đều bị từ chối **trước khi `joblib.load` được gọi**.
- **VERIFY:** `pytest backend/tests/test_security_guards.py -v` + `unittest research.bankruptcy.tests.test_runtime`.

### `T-008` — Hoàn thiện Audit Trail, IP/Email Hash Failed Login & Khử Pydantic Leak
- **Implements:** `INV-05`, `SEC-005`, `SEC-006`, `ARCH-005` · **Depends on:** `T-004`
- **Files:**
  - Modify: `backend/app/core/config.py` (thêm `trusted_proxies: list[str] = []`)
  - Modify: `backend/app/modules/audit/middleware.py`
  - Modify: `backend/app/modules/admin/router.py`
  - Modify: `backend/app/modules/alerts/{router,service}.py`
  - Modify: `backend/app/modules/screening/{router,service}.py`
  - Modify: `backend/app/modules/reporting/router.py`
  - Modify: `backend/app/modules/watchlist/router.py`
  - Modify: `backend/tests/modules/test_admin.py`
  - Modify: `backend/tests/modules/test_alerts.py`
- **RED → GREEN:**
  - Test trên SQL Server thật: failed login ghi `client_ip` + `email_sha256_prefix`; non-admin gọi cả 10/10 route Admin (gồm `rollback`, `batch-scoring`, `jobs/{id}`) trả `403` và đều tạo dòng trong `audit_logs`; tạo/sửa/xóa AlertRule & ScreeningView đều ghi `audit_logs`; `PATCH /alerts/rules/{id}` sai schema trả lỗi sạch (không chứa `"pydantic"` hoặc `"ValidationError"`).
- **VERIFY:** `pytest backend/tests/modules/test_admin.py backend/tests/modules/test_alerts.py -v` (chỉ chạy nhánh SQL Server thật!).

---

## PHASE 2 — DB Migration `0008`, Quản trị Model, Chống Split-Brain & Khử Bão Alert

### `T-009` — Alembic Migration `0008`: Multi-Family Single-Production Constraint, `score_revisions`, `bankruptcy_assessments`, `run_purpose`, `current_interest_shortfall` & Secondary Indexes
- **Implements:** `INV-02`, `INV-06`, `INV-07`, `INV-08`, `INV-09`, `INV-18`, `GC-04` · **Depends on:** `T-002`
- **Files:**
  - Create: `backend/alembic/versions/0008_governance_indexes_and_history.py`
  - Create: `backend/app/modules/bankruptcy/models.py`
  - Modify: `backend/app/modules/model_versions/models.py`
  - Modify: `backend/app/modules/scores/models.py`
  - Modify: `backend/app/modules/alerts/models.py`
  - Modify: `backend/tests/db/test_models.py`
- **Interfaces:**
  - `model_versions`: thêm `model_family NVARCHAR(32) NOT NULL DEFAULT 'vn_distress'` (`CHECK IN ('vn_distress', 'us_bankruptcy')`), `artifact_sha256 NOT NULL`, `rolled_back_at DATETIME2 NULL`, filtered unique index `ux_model_versions_single_production` trên `(model_family, stage) WHERE stage = 'production'`.
  - `scores`: thêm `run_purpose NVARCHAR(20) NOT NULL DEFAULT 'production'`, `current_interest_shortfall BIT NULL`, index `ix_scores_version_year_company` & `ix_scores_company_year_scored_at`.
  - Bảng mới `score_revisions`: `id, company_id, fiscal_year, model_version, run_purpose, score, prediction, threshold, current_interest_shortfall, breakdown, scored_at, superseded_at, batch_id`.
  - Bảng mới `bankruptcy_assessments` (tách hoàn toàn khỏi `scores`): `id, user_id (FK users.id), display_name, report_year, target_year, market ('US'), input_unit, model_version, artifact_sha256, score, prediction, threshold_used, altman_z, altman_zone, calibrated, features_json, contributions_json, created_at` + index `(user_id, created_at DESC)`.
  - `alerts`: thêm `trigger_fingerprint NVARCHAR(128) NULL`, index `ix_alerts_inbox` (`rule_id, triggered_at DESC`), `ix_alerts_assignee` (`assigned_to, triggered_at DESC`), `ix_alerts_company` (`company_id`).
  - `audit_logs`: index `ix_audit_logs_created` (`created_at DESC, id DESC`), `ix_audit_logs_action_entity` (`action, entity_id`).
  - `reports`: index `ix_reports_owner_created` (`generated_by, created_at DESC`).
- **RED → GREEN:** Test nâng cấp trên SQL Server 2022 thật có sẵn dữ liệu từ `0007`: `upgrade head → kiểm tra insert 2 production model cùng model_family bị DB IntegrityError NHƯNG insert 1 'vn_distress' + 1 'us_bankruptcy' production cùng lúc HỢP LỆ → downgrade -1 → upgrade head`.
- **VERIFY:** `pytest backend/tests/db/test_models.py -v` trên SQL Server 2022 thật → 0 skipped, 0 failed.

### `T-010` — Sửa Lỗi Rollback Ping-Pong (`v3 → v2 → v1`), Multi-Family Registry (`vn_distress` | `us_bankruptcy`), `/ready` Tách Biệt & Giảm Phạm vi `model_lock`
- **Implements:** `INV-06`, `INV-08`, `ARCH-001`, `ARCH-003` · **Depends on:** `T-009`
- **Files:**
  - Modify: `backend/app/modules/model_versions/{registry,runtime}.py`
  - Modify: `backend/app/modules/admin/{schemas,service,router}.py`
  - Modify: `backend/app/api/router.py`
  - Modify: `backend/app/main.py`
  - Modify: `backend/scripts/register_model.py`
  - Modify: `backend/tests/modules/test_admin.py`
- **Interfaces:**
  - `get_production_version(session, family: Literal['vn_distress', 'us_bankruptcy'] = 'vn_distress')` và `register_model.py --family {vn_distress,us_bankruptcy}`.
  - `RollbackRequest(BaseModel)`: `target_version_id: int | None = None`. Khi mặc định: lọc trong **cùng `model_family`**, bỏ qua các version có `rolled_back_at IS NOT NULL`, chọn `ARCHIVED` có `promoted_at DESC` gần nhất và gắn `current.rolled_back_at = utc_timestamp()`.
  - `promote(version_id)` chấp nhận `stage in {STAGING, ARCHIVED}` (chỉ archive production cũ **trong cùng `model_family`**, xóa `rolled_back_at = None` khi re-promote).
  - `POST /api/v1/admin/jobs/batch-scoring` từ chối (`422`) nếu chọn `model_version_id` thuộc `model_family == 'us_bankruptcy'`.
  - `_activate()` sau commit xoay vòng `CACHE_GENERATION_KEY` trên Redis (dùng `decode_responses=True`) khi `model_family == 'vn_distress'`.
  - `GET /ready` báo tách biệt trạng thái `vn_distress_model` và `us_bankruptcy_model` (lỗi một họ không làm hỏng họ kia).
  - `resolve_active_model()` gọi SQL ngoài `state.model_lock`; `state.models` dùng `OrderedDict` LRU max 8 entries mỗi họ.
  - `register_model.py` dọn `destination` trên mọi `Exception` (không chỉ `IntegrityError`).
- **RED → GREEN:** Test trên SQL Server + Redis thật: promote `v1 → v2 → v3` (cùng `vn_distress`) → rollback 1 về `v2` → rollback 2 về **`v1`** (không quay lại `v3`!); promote `us_bankruptcy` v1 không ảnh hưởng `vn_distress` production; batch scoring từ chối `us_bankruptcy` với `422`; kiểm tra Redis `CACHE_GENERATION_KEY` là UTF-8 sạch (không chứa `"b'"`).
- **VERIFY:** `pytest backend/tests/modules/test_admin.py -v` → PASS, 0 skipped.

### `T-011` — Khử Bão Alert Hàng tuần, Cô lập Shadow Batch & Lưu `score_revisions`
- **Implements:** `INV-07`, `INV-09`, `ARCH-002`, `DEF-01`, `DEF-06`, `BL-03`, `BL-06` · **Depends on:** `T-009`
- **Files:**
  - Modify: `backend/app/workers/{celery_app,scoring,alerts}.py`
  - Modify: `backend/app/modules/alerts/{evaluator,service,schemas}.py`
  - Modify: `backend/app/modules/watchlist/service.py` (khi soft-delete watchlist → tắt rules liên quan)
  - Modify: `backend/tests/modules/test_alerts.py` (xóa SQLite shim, chạy trên SQL Server thật!)
  - Modify: `backend/tests/modules/test_background_release.py` (bắt buộc chạy trên Redis thật, bỏ fallback `memory://`!)
- **Interfaces:**
  - `weekly-batch-scoring` kwargs: `{"year": None, "overwrite": False}`.
  - `summary` của `run_batch_scoring` thêm `run_purpose: "production" | "shadow"` và `ineligible_entity: int`.
  - `_run_batch`: nếu `version.stage != PRODUCTION` → `run_purpose = "shadow"`, **bỏ qua** `evaluate_alert_rules` và **bỏ qua** xóa cache; nếu `summary["scored"] == 0` → **bỏ qua** `evaluate_alert_rules`.
  - `evaluate_alert_rules`: tạo `trigger_fingerprint` từ `(rule_type, sorted_trigger_state)`; không tạo alert trùng khi alert gần nhất của `(rule_id, company_id, fiscal_year, model_version)` có cùng `trigger_fingerprint`.
  - `risk_level_change`: kích hoạt cho `prior_level in {"low", "medium"} and current_level == "high"` (có thể tùy chọn qua `config.transitions`).
  - `AlertService.acknowledge()`: đồng thời đặt `alert.is_read = True`.
  - `workers/alerts.py`: sử dụng cùng thứ tự khóa với `workers/scoring.py` để triệt tiêu deadlock AB-BA.
- **RED → GREEN:** Test thật trên SQL Server + Redis + Celery:
  1. Chạy batch 4 lần liên tiếp (initial + no-op + 2 `overwrite=True` với dữ liệu không đổi) → đúng **1 alert** và `scored_at` **không đổi**.
  2. Chạy `overwrite=True` khi dữ liệu đổi làm thay đổi điểm → tạo dòng trong `score_revisions`, cập nhật `scored_at`, và tạo alert mới nếu fingerprint đổi.
  3. Chạy batch với `staging` model → ghi `run_purpose='shadow'`, **`alerts_created == 0`**, cache Redis không đổi.
  4. `medium → high` sinh alert; `acknowledge()` đặt `is_read == True`; xóa watchlist vô hiệu hóa rule của watchlist đó.
- **VERIFY:** `pytest backend/tests/modules/test_alerts.py backend/tests/modules/test_background_release.py -v` trên SQL Server + Redis thật → PASS, 0 skipped.

### `T-012` — Thống nhất Nguồn Đọc Active Production Model trên Toàn bộ 8 Module (Xóa Split-Brain)
- **Implements:** `INV-06`, `ARCH-003`, `DEF-02` · **Depends on:** `T-010`, `T-011`
- **Files:**
  - Modify: `backend/app/modules/portfolio/service.py`
  - Modify: `backend/app/modules/analytics/service.py`
  - Modify: `backend/app/modules/companies/service.py`
  - Modify: `backend/app/modules/watchlist/service.py`
  - Modify: `backend/app/modules/reporting/service.py`
  - Modify: `backend/app/db/load_universe.py` (xoay vòng Redis `CACHE_GENERATION_KEY` sau `store_universe`)
  - Modify: `backend/tests/modules/test_portfolio.py` (thay Redis dict-mock bằng Redis thật!)
  - Modify: `backend/tests/modules/test_companies.py`
  - Modify: `backend/tests/modules/test_watchlist.py`
- **Interfaces:**
  - `annual_scores(first_year, last_year, *, model_version: str)` lọc bắt buộc `Score.model_version == model_version, Score.run_purpose == "production"`.
  - Mọi service (`PortfolioService`, `market_analytics`, `company_analytics`, `CompanyService`, `WatchlistService`, `ReportingService`) nhận `active_model_version` từ `resolve_active_model()` (trả danh sách/score rỗng có `active_model_version` rõ ràng nếu chưa chấm năm đó, tuyệt đối không fallback sang staging/rolled-back model).
- **RED → GREEN:** Test tích hợp trên SQL Server + Redis thật: chấm `v1 (score=0.1)` → promote & chấm `v2 (score=0.9)` → chấm `staging_v3 (score=0.99)` → rollback `v2 → v1` → gọi đồng thời cả 8 endpoint (`Portfolio`, `Analytics`, `Companies`, `Screening`, `Watchlist`, `Company PDF`, `Watchlist Excel`, `Screening Excel`) → **100% đều trả `v1 (0.1)`**, `0` dữ liệu từ `v2` hay `staging_v3`.
- **VERIFY:** `pytest backend/tests/modules/test_portfolio.py backend/tests/modules/test_companies.py backend/tests/modules/test_watchlist.py backend/tests/modules/test_screening.py -v` trên SQL Server + Redis thật → PASS, 0 skipped.

### `T-013` — Cập nhật Admin UI Quản trị Đa họ Model (`vn_distress` & `us_bankruptcy`) & Batch Shadow
- **Implements:** `INV-06`, `INV-07`, `INV-08`, `UX-09`, `ARCH-006` · **Depends on:** `T-010`, `T-011`
- **Files:**
  - Modify: `frontend/src/pages/admin.tsx`
  - Modify: `frontend/src/lib/generated-api.ts`
- **RED → GREEN:**
  - Bảng `Phiên bản mô hình` hiển thị cột `Họ mô hình` (`Kiệt quệ VN` | `Phá sản US`) và bộ lọc theo họ, hiển thị nhãn tiếng Việt cho `stage` (`Sản xuất / Thử nghiệm / Lưu trữ / Đã hoàn tác`), chỉ hiện nút Rollback khi có ứng viên rollback hợp lệ **trong cùng họ** và **nêu rõ tên version đích** trong hộp xác nhận; cho phép nút Re-promote trên version `archived`.
  - Dropdown batch scoring HOSE/HNX chỉ liệt kê `model_family === 'vn_distress'`, ghi rõ `"{version} ({stage})"`, hiển thị cảnh báo chế độ **Shadow** khi chọn model khác `production`.
  - Hiển thị bảng tóm tắt job thân thiện (không `<pre>` JSON thô), dừng poll `PENDING` sau tối đa 30 lần (2 phút) kèm nút "Kiểm tra lại".
- **VERIFY:** `cd frontend && npm test && npm run build`.

---

## PHASE 3 — Toàn vẹn Tài chính–Kế toán, Peer/Altman, PDF & Luồng Analyst

### `T-014` — Hợp nhất Parser Số Nghiêm ngặt (Khử Lỗi 1.000x)
- **Implements:** `INV-10`, `FIN-001`, `DEF-05` · **Depends on:** `T-003`
- **Files:**
  - Create: `frontend/src/lib/number-input.ts`
  - Modify: `frontend/src/lib/statement-import.ts`
  - Modify: `frontend/src/lib/bankruptcy-input.ts`
  - Modify: `frontend/tests/statement-import.test.mjs`, `frontend/tests/bankruptcy-input.test.mjs`
- **Interfaces:**
  - `parseStrictViNumber(raw: string, opts?: { allowAccountingParens?: boolean }): number | null` (trả `null` cho chuỗi rỗng, `NaN` cho chuỗi sai định dạng).
- **RED → GREEN:** Viết unit test khẳng định:
  - Hợp lệ: `"0"→0`, `"1.500"→1500`, `"12.345.678,5"→12345678.5`, `"(2.500,5)"→-2500.5`, `"-0,5"→-0.5`, `"0,500"→0.5`.
  - **Bị từ chối (`NaN`):** `"0.500"`, `"1.50"`, `"1000.500"`, `"(2.50)"`, `"1.2345"`, `"1.23.456"`.
- **VERIFY:** `cd frontend && npm test && npm run build` → 0 failed.

### `T-015` — Cô lập Tổ chức Tài chính, Sửa RD-003, Peer Median, Altman Z″ NCI & Cờ Nghị định 155/2020
- **Implements:** `INV-11`, `INV-12`, `FIN-002`, `FIN-003`, `FIN-004`, `RD-003` · **Depends on:** `T-012`
- **Files:**
  - Modify: `backend/app/db/load_universe.py`
  - Modify: `backend/app/modules/companies/{schemas,service}.py`
  - Modify: `backend/app/modules/portfolio/service.py`
  - Modify: `backend/app/modules/analytics/{altman,schemas,service}.py`
  - Create: `backend/app/modules/analytics/regulatory.py`
  - Modify: `backend/tests/db/test_load_universe.py`
  - Modify: `backend/tests/modules/test_companies.py`
  - Modify: `backend/tests/modules/test_portfolio.py`
  - Modify: `backend/tests/modules/test_analytics.py`
- **Interfaces:**
  - `load_universe`: chỉ tạo `reported_ratios` khi `reported["entity_type"] == "non_financial"`; lưu thêm `separate_noncontrolling_interest` vào `reported_financials` nếu hiện diện trong parquet.
  - `_size_groups(year)` trong `portfolio/service.py` dùng `fiscal_exchange()` **VÀ** lọc `JSON_VALUE(feature_data, '$.reported_financials.entity_type') == 'non_financial'`.
  - `CompanyService._peers()` lọc `entity_type == 'non_financial'`; `PeerMetric` thêm `peer_median: float | None` và `industry_median: float | None`.
  - `altman_z()`: dùng `total_equity = equity + (separate_nci or 0)`; gắn `flags: list[str]` (ví dụ `["near_zero_liabilities"]` khi `liabilities < 0.01 * total_assets`).
  - `evaluate_vn_regulatory_flags(history: list[ReportedFinancials]) -> RegulatoryFlags` tính `negative_equity`, `accumulated_loss`, `consecutive_losses_2y`, `consecutive_losses_3y` (Nghị định 155/2020/NĐ-CP Điều 120).
- **RED → GREEN:**
  - Test với dữ liệu parquet thật + fixture chuyển sàn `HOSE ↔ HNX` + fixture ngân hàng lớn + fixture ngoại lai `PTC (+81.425%)`: chứng minh 0 ngân hàng trong peer/size-bucket, `Portfolio _size_groups` khớp 100% `Companies _peers` khi chuyển sàn, `peer_median` không bị kéo lệch bởi ngoại lai, Altman dùng đúng tổng vốn chủ có NCI, và cờ Nghị định 155 bắt đúng lỗ 2/3 năm & âm vốn chủ.
  - Bổ sung test HTTP thật cho `GET /api/v1/analytics/market` và `/api/v1/analytics/companies/{ticker}` trong `test_analytics.py`.
- **VERIFY:** `pytest backend/tests/db/test_load_universe.py backend/tests/modules/test_analytics.py backend/tests/modules/test_portfolio.py backend/tests/modules/test_companies.py -v` trên SQL Server thật → 0 skipped.

### `T-016` — Sửa RD-002 (PDF Provenance), Khử `missingindicator_*` SHAP, Bỏ `%` Cho Điểm Chưa Hiệu Chuẩn & SHAP Web Parity
- **Implements:** `INV-13`, `RD-002`, `MR-002`, `FIN-005`, `QA-002`, `BL-01`, `BL-02`, `BL-07` · **Depends on:** `T-015`
- **Files:**
  - Modify: `backend/app/modules/reporting/{pdf,excel,service}.py`
  - Modify: `backend/app/modules/companies/service.py` (tái tạo SHAP on-the-fly tại `score_breakdown`)
  - Modify: `backend/app/modules/inference/{statements,explanations,schemas}.py`
  - Modify: `backend/tests/modules/test_reporting.py` (đảo ngược lại dòng 81: **bắt buộc assert có `model_version`, `threshold`, `UTC`, disclaimer!**)
  - Modify: `frontend/src/lib/{format,risk}.ts`
  - Modify: `frontend/src/components/{scoring-result,risk-factors}.tsx`
  - Modify: `frontend/src/pages/{dashboard,analytics,company-profile,compare,screening,watchlists,alerts}.tsx`
  - Modify: `frontend/tests/*.test.mjs`
- **RED → GREEN:**
  - `pdf.py`: in `model_version`, `threshold`, `calibrated`, `target_definition`, `current_interest_shortfall`, timestamp `UTC`, disclaimer `retrospective research, not point-in-time backtest`; dùng format điểm `0,000` (không `%` cho uncalibrated score); sửa `_percent()` cho tỷ số không bị chặn `>99,9%`; dùng `peer_median` trong bảng đối chiếu.
  - `excel.py`: đặt `cell.number_format = "@"` và chống formula injection (`quotePrefix = True` hoặc tiền tố an toàn) trên ô văn bản.
  - `statements.py`: sửa `year >= date.today().year` thành yêu cầu năm đã kết thúc (hoặc thông báo rõ năm hiện tại chưa kiểm toán), cân đối `debt_to_assets + equity_to_assets ≈ 1` cho `score_company_ratios`.
  - `explanations.py` / `format.ts` / `pdf.py`: ánh xạ mọi `missingindicator_<col>` sang nhãn tiếng Việt sạch (và chỉ đưa vào top factors nếu giá trị thực sự thiếu `indicator == 1`, gom phần baseline của indicator = 0 vào phần nền), kiểm tra trên toàn bộ 629 DN 2025 có **0 chuỗi `"missingindicator"`** xuất hiện ở UI/PDF.
  - `ScoringResult`: đồng bộ 3 bậc `low / medium / high` và hiển thị `model_version`, `threshold`, `current_interest_shortfall`.
- **VERIFY:** `pytest backend/tests/modules/test_reporting.py backend/tests/modules/inference/test_statements.py -v` + `cd frontend && npm test && npm run build`.

### `T-017` — Nâng cấp Luồng Analyst: Watchlist Read-Only GET, `users/assignable`, Reports Metadata & Analytics 2 Chiều
- **Implements:** `INV-14`, `INV-15`, `DEF-07`, `DEF-11`, `BL-05`, `BL-08`, `UX-01`..`UX-10` · **Depends on:** `T-012`, `T-016`
- **Files:**
  - Create: `backend/app/modules/users/router.py`
  - Modify: `backend/app/api/router.py`
  - Modify: `backend/app/modules/watchlist/{router,schemas,service}.py`
  - Modify: `backend/app/modules/alerts/{schemas,service}.py` (thêm `can_assign: bool`)
  - Modify: `backend/app/modules/reporting/{schemas,service}.py` (thêm `ticker`, `fiscal_year`, `watchlist_id`, `file_available`)
  - Modify: `frontend/src/pages/{watchlists,alerts,reports,analytics,company-profile,screening}.tsx`
  - Modify: `frontend/src/lib/{api,generated-api}.ts`, `frontend/src/lib/session.tsx`
  - Modify: `backend/tests/modules/{test_watchlist,test_alerts,test_reporting}.py`
- **RED → GREEN:**
  - `GET /watchlists/{id}` 2 lần liên tiếp trả cùng `previous_viewed_at` & cùng `new_alerts`; chỉ thay đổi sau khi gọi `POST /watchlists/{id}/ack-view`.
  - `compare_scores()` trả `score_delta = None, basis_changed = True` khi khác `model_version`.
  - `GET /api/v1/users/assignable` trả `200` cho `analyst`/`admin`, `403` cho `viewer`, chỉ trả `id, full_name, role` của user active (không lộ email/password).
  - UI Watchlist/Alerts mở link `#/companies/{ticker}?year={fiscal_year}`; Reports ẩn/disable nút tải khi `file_available === false`; Market Analytics `"Tín hiệu trái chiều"` bắt cả 2 chiều; Company Profile hiển thị `size_group`, `size_percentile`, peer score, cờ Nghị định 155 và không cắt mất lịch sử >20 năm; cảnh báo trước hết hạn JWT & lưu nháp form nhập tay trong `sessionStorage`.
- **VERIFY:** `pytest backend/tests/modules/test_watchlist.py backend/tests/modules/test_alerts.py backend/tests/modules/test_reporting.py -v` + `cd frontend && npm test && npm run build`.

### `T-018` — Kiểm thử Browser Playwright Luồng Tài chính & Analyst End-to-End
- **Implements:** `INV-10`, `INV-12`, `INV-13`, `INV-14`, `INV-15`, `INV-20` · **Depends on:** `T-014`, `T-016`, `T-017`
- **Files:**
  - Create: `frontend/e2e/analyst-workflow.spec.ts`
- **RED → GREEN:** Kịch bản chạy trình duyệt thật trên stack thật (không mock network!):
  1. Custom Statement Scoring nhập `"0.500"` bị chặn lỗi định dạng; nhập số vi-VN hợp lệ nhận điểm thang `0–1`, 3 bậc rủi ro, SHAP sạch (không `missingindicator_`) và cờ `current_interest_shortfall`.
  2. Watchlist tạo danh sách → mở chi tiết → bấm vào mã (đúng `?year=`) → quay lại vẫn còn badge chưa ack → bấm "Đánh dấu đã xem" mới xóa badge.
  3. Tải PDF công ty và xác nhận trong bảng Reports hiển thị đúng ticker, năm, `model_version` và tải thành công.
- **VERIFY:** `PLAYWRIGHT_BASE_URL=... npm run test:e2e` → PASS 100%.

---

## PHASE 4 — Nâng cấp US Bankruptcy thành Workbench Production Đầy đủ cho End-User

### `T-019` — US Bankruptcy Production Backend: Multi-Family Registry, Strict Validation, Altman Z (1968), CSV Batch, History DB & PDF Report
- **Implements:** `INV-06`, `INV-18`, `MR-003`, `ARCH-004`, `ARCH-006` · **Depends on:** `T-007`, `T-010`, `T-016`
- **Files:**
  - Create: `backend/app/modules/bankruptcy/altman_us.py` (tính Altman Z 1968 cho DN niêm yết Mỹ từ `X1, X8, X9, X10, X12, X14, X15, X17`: `1.2*WC/TA + 1.4*RE/TA + 3.3*EBIT/TA + 0.6*MV/TL + 1.0*Sales/TA`, ngưỡng `1.81 / 2.99`)
  - Modify: `backend/app/modules/bankruptcy/{schemas,service,router}.py`
  - Modify: `backend/app/modules/reporting/{pdf,schemas,service,router}.py` (thêm `POST /api/v1/reports/bankruptcy/{assessment_id}` & `report_type='bankruptcy'`)
  - Modify: `backend/app/db/install_release.py` (đăng ký tự động release US Bankruptcy vào `model_versions(model_family='us_bankruptcy')` khi registry chưa có)
  - Create: `backend/tests/modules/test_bankruptcy.py`
- **Interfaces:**
  - **Luôn bật mặc định ở Production** (dùng active production model của `model_family='us_bankruptcy'` từ registry, fallback bootstrap SHA-256).
  - `BankruptcyRequest`: khóa `market: Literal["US"] = "US"`, `save_history: bool = True`, `@field_validator('report_year')` kiểm tra `1999 <= v <= date.today().year` động tại runtime; thực thi `nonnegative: true` cho `X2, X3, X5, X8, X10, X11, X14, X17`, `X10 > 0`, `X1 <= X10`, `X14 <= X17`, `X5 <= X1`.
  - `POST /api/v1/bankruptcy/predict`: trả `score`, `prediction`, `threshold_used`, `model_version`, `artifact_sha256`, `calibrated`, `altman_z_1968`, `contributions`, `assessment_id`.
  - `POST /api/v1/bankruptcy/predict/batch`: nhận `rows: list[BankruptcyBatchRow]` (`1 <= len <= 200`), trả kết quả hoặc lỗi theo từng `row_id` giữ nguyên thứ tự.
  - `GET /api/v1/bankruptcy/assessments` & `DELETE /api/v1/bankruptcy/assessments/{id}`: phân trang lịch sử phân tích của user hiện tại (admin xem tất cả, xóa chỉ chủ sở hữu, tách hoàn toàn khỏi `scores`).
  - `POST /api/v1/reports/bankruptcy/{assessment_id}`: xuất PDF có `model_version`, `threshold`, `artifact_sha256`, `calibrated`, `Altman Z (1968)`, biểu đồ SHAP, bảng metric gồm cả `unseen_companies`, timestamp `UTC`, disclaimer đầy đủ.
  - `BankruptcyInfo`: thay toàn bộ `dict` thô bằng `BankruptcyExample`, `BankruptcyMetrics` (gồm `unseen_companies` & `seen_company_overlap_ratio`), `BankruptcySplit`.
  - `bankruptcy/service.py`: `encoding='utf-8'` cho `metrics.json`, log đầy đủ exception tại `router.py` trước khi trả `503`.
- **RED → GREEN:** Test trên FastAPI app + SQL Server 2022 thật (có JWT + DB + `AuditMiddleware` thật, **không override auth/DB**!):
  1. Gửi `market="VN"` → `422`; gửi `X10=-500` / `X8=-1000` / `X1 > X10` → `422`.
  2. Gửi hồ sơ US hợp lệ → `200`, có `altman_z_1968` khớp tính tay, lưu vào `bankruptcy_assessments` (không tạo dòng trong `scores`), ghi `audit_logs` không chứa raw features.
  3. Gửi batch 201 dòng → `422`; gửi batch hỗn hợp 2 dòng hợp lệ + 1 dòng âm `X10` → `200` trả đúng 2 kết quả + 1 lỗi theo `row_id`.
  4. Tạo & tải PDF `POST /api/v1/reports/bankruptcy/{id}` → giải mã `pypdf` xác nhận chứa `model_version`, `threshold`, `Altman Z`, `UTC`, `unseen_companies`; user khác tải trả `404`.
- **VERIFY:** `pytest backend/tests/modules/test_bankruptcy.py -v` + `unittest discover -s research/bankruptcy/tests -v` → 0 skipped, 0 failed.

### `T-020` — US Bankruptcy Production Frontend Workbench: Điều hướng Tách bạch, Altman Z (1968), CSV Batch, Lịch sử & Xuất PDF
- **Implements:** `INV-18`, `MR-004`, `UX-06` · **Depends on:** `T-014`, `T-019`
- **Files:**
  - Modify: `frontend/src/App.tsx` (tách sidebar thành 2 nhóm rõ ràng: **`Kiệt quệ tài chính (VN)`** và **`Dự báo phá sản (US)`**, bật mặc định ở Production)
  - Modify: `frontend/src/pages/bankruptcy.tsx`
  - Modify: `frontend/src/pages/reports.tsx` (hiển thị thêm nhãn loại báo cáo `Phá sản US`)
  - Modify: `frontend/src/lib/bankruptcy-input.ts` (dùng `Schema<...>` từ `generated-api.ts` + CSV parser tối đa 200 dòng có preview lỗi từng dòng)
  - Modify: `frontend/src/lib/generated-api.ts`
  - Create: `frontend/e2e/bankruptcy-workbench.spec.ts`
- **RED → GREEN:**
  - Xóa dropdown `Việt Nam · thử nghiệm`; khóa cố định `Hoa Kỳ (NYSE/NASDAQ · US GAAP)` kèm banner chuyển hướng nhẹ sang `#/scoring` cho người dùng cần đánh giá DN Việt Nam.
  - Thực thi kiểm tra `nonnegative` & `parseStrictViNumber` ở client; hỗ trợ tab **Nhập đơn lẻ** + **Nhập CSV hàng loạt (≤ 200 hồ sơ)** + **Lịch sử đã phân tích** + nút **Xuất báo cáo PDF**.
  - Hiển thị song song **Điểm ML Phá sản + Altman Z (1968)**, và hiển thị bắt buộc khối so sánh trung thực **`Toàn bộ tập test (82,2% DN trùng)` vs `DN chưa từng thấy (unseen_companies: AP · Precision · Recall)`**.
- **VERIFY:** `cd frontend && npm test && npm run build` + Playwright `bankruptcy-workbench.spec.ts` (nhập tay + CSV batch + xem lịch sử + xuất PDF trên stack thật).

---

## PHASE 5 — Đồng bộ Lineage, Mô hình HOSE/HNX v3 Chuẩn VAS, US Ratio Benchmark & Full E2E Sign-Off

### `T-021` — Đồng bộ Lineage `release/runtime/` & Lưu Đầy đủ `baseline_delta_F2` / Conditional Metrics
- **Implements:** `INV-16`, `MR-001` · **Depends on:** `T-009`, `T-015`
- **Files:**
  - Modify: `backend/app/db/install_release.py`
  - Modify: `backend/app/db/load_universe.py` (lưu `current_interest_shortfall` vào `scores` khi import)
  - Create: `backend/tests/db/test_install_release.py`
  - Regenerate (có hash kiểm chứng): `release/runtime/scoring_dataset.csv` & `release/runtime/checksums.sha256` (khớp 100% cùng 1 lineage với `financial_distress_model.joblib` và `run_summary.json` — không còn lệch `CVT 2024` `TP=184` vs `185`!)
- **RED → GREEN:**
  - Test chứng minh `install_release.py` từ chối checksum sai, lưu đủ `baseline_delta_F2`, `baseline_delta_AP`, `limitations` vào `ModelVersion.metrics`, và chấm lại `release/runtime/scoring_dataset.csv` bằng `release/runtime/financial_distress_model.joblib` khớp chính xác 100% `TP/FP/FN/TN` trong `run_summary.json` (0 dòng lệch).
- **VERIFY:** `pytest backend/tests/db/test_install_release.py -v` trên SQL Server thật → PASS, 0 skipped.

### `T-022` — Pipeline Nghiên cứu & Huấn luyện HOSE/HNX v3 (EBIT Chuẩn VAS + 2 Giai đoạn Onset / Continuation + Calibration)
- **Implements:** `INV-17`, `MR-STR-01`, `MR-STR-02`, `ADR-001` · **Depends on:** `T-021`
- **Files:**
  - Create: `research/distress_v3/__init__.py`
  - Create: `research/distress_v3/features.py` (tính `ebit_vas = pretax_income + normalized_interest`, tách rõ với `is_ebit`, kiểm tra 26 tỷ số + lag masking sạch)
  - Create: `research/distress_v3/labels.py` (tách `y_onset` trên `bad_t == 0` và `y_continuation` trên `bad_t == 1`)
  - Create: `research/distress_v3/train.py` (temporal split + embargo + CV + out-of-fold calibration + đối chứng Altman Z″ & accounting gap + bootstrap 2.000 lần theo ticker)
  - Create: `research/distress_v3/tests/test_distress_v3.py`
- **RED → GREEN:**
  - Test đơn vị chống rò rỉ tương lai, kiểm tra `ebit_vas` trên các ca thực tế (`VIC`, `MSN` không còn bị gán sai do loại bỏ doanh thu tài chính), kiểm tra tách tập `bad_t=0` vs `bad_t=1`, kiểm tra calibrator chỉ fit trên fold/validation tách biệt.
  - Xuất báo cáo thực nghiệm trung thực vào `artifacts/distress-v3-<run_id>/`: nếu mô hình ML thắng baseline có ý nghĩa (CI95 > 0) mới đóng gói artifact `staging` chờ Human Owner duyệt promote; nếu không thắng, báo cáo trung thực và giữ ở trạng thái nghiên cứu.
- **VERIFY:** `pytest research/distress_v3/tests/test_distress_v3.py -v` + chạy tái lập `python -m research.distress_v3.train` tạo đủ manifest SHA-256.

### `T-023` — Nâng cấp Mô hình Production `us_bankruptcy_ratio_v2`: Tỷ số Bất biến Quy mô + Tối ưu Unseen + Đối chứng Altman Z (1968)
- **Implements:** `INV-19`, `MR-STR-03`, `ADR-001` · **Depends on:** `T-019`
- **Files:**
  - Create: `research/bankruptcy/ratios.py` (chuyển `X1–X18` thành 5 tỷ số Altman Z 1968 + tỷ số thanh khoản/đòn bẩy/sinh lời bất biến quy mô, loại bỏ 4 cột cộng tuyến thừa)
  - Create: `research/bankruptcy/train_ratios.py` (huấn luyện temporal + group-disjoint unseen CV, out-of-fold calibration, xuất gói artifact tương thích `register_model.py --family us_bankruptcy`)
  - Create: `research/bankruptcy/tests/test_ratios.py`
- **RED → GREEN:**
  - Test toán học bắt buộc: với mọi hệ số nhân tiền tệ `k ∈ {0.001, 1, 25, 1000, 25e9}`, **`abs(predict(k * X) - predict(X)) < 1e-12`** (bất biến quy mô tuyệt đối!).
  - Đối chứng trực tiếp trên cùng temporal split (`2016–2018`) và **`unseen_companies`** với **Altman Z (1968)** và mô hình raw-level v1; đóng gói artifact ở stage `staging` trong `model_versions(model_family='us_bankruptcy')` kèm bảng so sánh AP / ROC-AUC / Precision / Recall / F2 / Brier / ECE để Human Owner duyệt promote lên Production thay thế v1.
- **VERIFY:** `pytest research/bankruptcy/tests/test_ratios.py -v` → PASS, 0 skipped.

### `T-024` — Kiểm thử Toàn Stack Dữ liệu Thật (Real-Data E2E + Full Regression + Playwright + Security Check)
- **Implements:** `INV-01`..`INV-20`, `GATE-01`..`GATE-10` · **Depends on:** `T-013`, `T-018`, `T-020`, `T-021`, `T-022`, `T-023`
- **Files:**
  - Modify: `backend/tests/real_data_e2e.py` (thêm khẳng định: PDF VN & PDF US Bankruptcy chứa `model_version` & `threshold` & `UTC`, rollback 3 phiên bản độc lập từng `model_family`, shadow isolation, `APP_ENV=production` tắt signup nhưng **Workbench US Bankruptcy vẫn hoạt động đầy đủ** với `market="US"`, CSV batch, `bankruptcy_assessments` & PDF, 0 ngân hàng trong peer HOSE/HNX, 0 `missingindicator_` trong SHAP API/PDF)
  - Modify: `docs/audit/reports/` (tạo báo cáo hậu kiểm mới sau khi hoàn tất — không sửa báo cáo cũ `2026-12-03-riskdesk-initial.md`)
- **VERIFY:**
  1. `pwsh -File backend/tests/run-real-data-e2e.ps1 -BackendRegression` → exit 0, **0 failed, 0 skipped**.
  2. `cd frontend && npm test && npm run build && npm run test:e2e` → exit 0, **0 failed, 0 skipped**.
  3. `python -m unittest discover -s research/bankruptcy/tests -v` & `pytest research/distress_v3/tests -v` → exit 0, **0 failed, 0 skipped**.
  4. Chạy quét chống mẫu cấm (`GATE-03` trong `07-VERIFICATION-AND-ANTI-FAKE-GATES.md`) → **0 vi phạm**.
