# 03 — Đặc tả Kỹ thuật & Nghiệp vụ Chuẩn (`SPEC`)

> Tài liệu này là **Hợp đồng Bất biến (Authoritative Contract)**. Mọi Coding Agent triển khai code và Reviewer Agent phản biện đều đối chiếu trực tiếp từng `INV-*` (Invariant) dưới đây. Mọi điều khoản không ghi ở đây thuộc **Non-Goals** — cấm tự ý mở rộng.

---

## 1. Ràng buộc Toàn cục (Global Constraints)

| Mã | Ràng buộc cố định | Giá trị / Chuẩn bắt buộc |
|---|---|---|
| `GC-01` | Runtime Python & Dependencies | Python `3.11`, FastAPI, SQLAlchemy 2.x, Alembic, Celery 5.x, Redis, scikit-learn `1.7.2`, joblib, SHAP, openpyxl, ReportLab, PyArrow (`[test]` bắt buộc có `pyarrow`). |
| `GC-02` | Database chính thức | SQL Server 2022 (`mssql+pyodbc`, ODBC Driver 18). Mọi truy vấn, migration, lock (`sp_getapplock`, `UPDLOCK/ROWLOCK`) và filtered index phải chạy và kiểm thử trên **SQL Server 2022 thật**, không chỉ SQLite. |
| `GC-03` | Frontend Runtime | Node.js `24` (CI: `24.14.0`), React + TypeScript + Vite. Mọi thay đổi OpenAPI backend phải tái tạo `frontend/src/lib/generated-api.ts` qua `npm run generate:api` và pass `npm run build` với 0 lỗi TypeScript. |
| `GC-04` | Không làm mất dữ liệu thật | Migration `0008+` phải hỗ trợ nâng cấp an toàn trên DB đã có sẵn dữ liệu từ `0001..0007` (không `DROP TABLE` dữ liệu người dùng/audit/scores). |
| `GC-05` | Không bịa số liệu hay metric ML | Không bao giờ gán `calibrated=True` nếu chưa có kiểm chứng hiệu chuẩn trên tập held-out; không bao giờ báo cáo metric test đã refit trên test; không hứa hẹn AUC/F2 trước khi đo thật. |
| `GC-06` | Bảo mật bí mật & `.env` | Cấm đọc, ghi, commit hoặc in nội dung `.env` thật vào log/test/audit. Chỉ dùng biến môi trường test cô lập. |

---

## 2. Danh mục 20 Bất biến Hệ thống (`INV-01`..`INV-20`)

### Nhóm A — Bảo mật, Cấu hình & Vòng đời Tài khoản

- **`INV-01` (Fail-Closed Environment):** `Settings.env` chấp nhận cả biến môi trường `ENV` và `APP_ENV` (`AliasChoices("ENV", "APP_ENV")`). Khi `env in {"staging", "production"}`: `self_registration_enabled == False`, bắt buộc khai báo tường minh `DATABASE_URL`, `REDIS_URL`, `JWT_SECRET` (≥ 32 byte UTF-8), không chứa `"*"` trong `CORS_ORIGINS`, và tắt `/docs`, `/redoc`, `/openapi.json` trừ khi bật cờ `ENABLE_API_DOCS=true`.
- **`INV-02` (Mandatory Integrity Before `joblib.load`):**
  - Cột `model_versions.artifact_sha256` là `NOT NULL` (64 ký tự hex lowercase).
  - Mọi đường dẫn nạp model (`load_model` bootstrap từ `MODEL_PATH`, `load_registered_model` từ registry, `bankruptcy.service.load_release`) **bắt buộc** xác minh SHA-256 trên **chính file handle đang mở** rồi `seek(0)` trước khi gọi `joblib.load()` (không TOCTOU, không cho phép `expected_sha256=None` trong runtime).
- **`INV-03` (Rate Limit & Request Bounds):**
  - Redis sliding-window/fixed-window rate limiter áp dụng cho: `POST /api/v1/auth/login` (tối đa 10 req/phút/IP + 5 req/phút/email), `POST /api/v1/auth/register` (tối đa 5 req/phút/IP), `POST /api/v1/reports/*` (tối đa 10 req/phút/user). Trả `429 Too Many Requests` kèm header `Retry-After`.
  - `POST /api/v1/inference/predict/batch` giới hạn `1 <= len(requests) <= 200` (vượt trả `422`).
  - Nginx cấu hình đầy đủ: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Content-Security-Policy` chặt chẽ (không phá React/Recharts/fonts).
- **`INV-04` (Unified Password Policy & Complete User Lifecycle):**
  - Mọi API tạo/đổi mật khẩu (`POST /auth/register`, `POST /admin/users`, `POST /auth/change-password`, `create_admin` CLI) dùng chung validator: `8 <= len(utf8_bytes) <= 72`, không chứa `\x00`, không chỉ gồm khoảng trắng (`password.strip() != ""`).
  - Admin UI (`#/admin → Tài khoản`) cung cấp đủ: Tạo, Đổi vai trò (chỉ user `is_active=True`), **Vô hiệu hóa** (`DELETE /api/v1/admin/users/{id}`, xác nhận trước khi chạy, chặn vô hiệu hóa admin cuối cùng với `409`), và **Kích hoạt lại** (`POST /api/v1/admin/users/{id}/reactivate`, tăng `auth_version` và ghi audit).
  - Bổ sung `POST /api/v1/auth/logout` (thu hồi `jti` vào Redis denylist tới hết hạn `exp`) và `POST /api/v1/auth/change-password` (xác minh mật khẩu cũ, tăng `auth_version`). `security.py` bắt buộc tồn tại claim `av` và `jti` trong JWT. Login chuẩn hóa `func.lower(User.email) == normalize_email(email)`.
- **`INV-05` (Complete & Safe Audit Trail):**
  - Failed login ghi `client_ip` (chỉ tin `X-Forwarded-For` khi cấu hình `TRUSTED_PROXIES`) và `email_sha256_prefix` (12 hex đầu, không lưu mật khẩu).
  - Gắn `@audit_action(..., failures_only=True)` lên `POST /admin/jobs/batch-scoring`, `GET /admin/jobs/{task_id}`, toàn bộ `/reports/*`, `/watchlists/*`.
  - Ghi audit transactional cho mutations của `alerts` (`rule.create/update/delete`, `alert.read/ack/assign`) và `screening` (`view.create/delete`).
  - `PATCH /api/v1/alerts/rules/{id}` không bao giờ rò rỉ chuỗi thô Pydantic `ValidationError` (`alerts/service.py:88`), trả lỗi đã lọc theo format chuẩn của `core/exceptions.py`.
  - Lỗi đọc/ghi `AuditLog` trong `AuditMiddleware` phải `logger.error(..., exc_info=True)` (không nuốt im).

### Nhóm B — Quản trị Đa họ Mô hình (`model_family`), Batch Scoring, Cache & Chống Split-Brain

- **`INV-06` (Single Canonical Production Model per `model_family` Across All Surfaces):**
  - Bảng `model_versions` có cột `model_family: NVARCHAR(32) NOT NULL DEFAULT 'vn_distress'` (`'vn_distress' | 'us_bankruptcy'`) và filtered unique index `ux_model_versions_single_production ON model_versions(model_family, stage) WHERE stage = 'production'`.
  - Mọi module giám sát HOSE/HNX (`Portfolio`, `Companies`, `Analytics`, `Screening`, `Watchlist`, `Alerts`, `Reporting` VN PDF & Excel) đều lấy điểm theo **`Score.model_version == active_production('vn_distress').version` AND `Score.run_purpose == 'production'`** (trừ các endpoint tra cứu lịch sử tường minh `?model_version=`).
  - Mọi luồng US Bankruptcy (`/api/v1/bankruptcy/*`, lưu lịch sử `bankruptcy_assessments`, xuất PDF US Bankruptcy) dùng **`active_production('us_bankruptcy')`** (với fallback bootstrap từ `BANKRUPTCY_RELEASE_PATH` đã kiểm SHA-256 khi registry chưa có bản ghi `'us_bankruptcy'`), tách biệt hoàn toàn với `scores` của HOSE/HNX.
  - **Không bao giờ** xảy ra tình huống sau `rollback(v2 → v1)` mà Screening hiện `v1` còn Dashboard/Profile/Watchlist/PDF vẫn hiện `v2`, và không bao giờ promote/batch chéo giữa `'vn_distress'` và `'us_bankruptcy'`.
- **`INV-07` (Staging/Shadow Isolation):**
  - Batch scoring HOSE/HNX chỉ chấp nhận `model_family == 'vn_distress'` (chọn `'us_bankruptcy'` trả `422`).
  - Batch scoring với `model_version_id` có `stage != 'production'` bắt buộc ghi `run_purpose = 'shadow'`, **không** gọi `evaluate_alert_rules()`, **không** cập nhật `CACHE_GENERATION_KEY`, và **không** xuất hiện trên màn hình giám sát production.
  - Dropdown chọn model ở Admin Batch Scoring (`admin.tsx`) chỉ liệt kê `model_family == 'vn_distress'`, bắt buộc hiển thị `"{version} ({stage})"` và cảnh báo rõ chế độ Shadow nếu chọn `staging`/`archived`.
- **`INV-08` (Acyclic Model Rollback, Re-Promotion & Isolated Readiness):**
  - `POST /api/v1/admin/model-versions/{id}/rollback` hoạt động độc lập trong cùng `model_family`, không bao giờ ping-pong quay lại version vừa bị rollback. Khi `v1 → v2 → v3` rồi `rollback(v3) → v2`, `v3` được gắn `rolled_back_at`, nên `rollback(v2)` phải quay về **`v1`** (hoặc chấp nhận `{"target_version_id": <id>}` cùng `model_family`).
  - Cho phép `POST /api/v1/admin/model-versions/{id}/promote` từ cả `staging` và `archived` (cùng `model_family`, sau khi kiểm tra SHA-256 và `validate_prediction()`).
  - `promote`, `rollback`, `batch_scoring(run_purpose='production')`, và `load_universe` **bắt buộc** xoay vòng `CACHE_GENERATION_KEY` trên Redis (dùng `decode_responses=True`, khóa sạch dạng `portfolio:v2:<uuid>:<key>`, không có `b'...'`).
  - `GET /ready` báo riêng trạng thái `vn_distress_model` và `us_bankruptcy_model`: lỗi model US khiến `/api/v1/bankruptcy/*` trả `503` nhưng **không** làm gián đoạn luồng VN Distress và ngược lại.
- **`INV-09` (Zero Duplicate Alert Storms & Immutable Score History):**
  - Celery Beat `weekly-batch-scoring` chạy với **`overwrite=False`**.
  - `workers/scoring.py` chỉ gọi `evaluate_alert_rules` khi `summary["scored"] > 0`.
  - Chống trùng lặp alert dựa trên khóa nghiệp vụ `(rule_id, company_id, fiscal_year, model_version, state_fingerprint)` — chạy lại batch trên dữ liệu không đổi phải trả **`alerts_created == 0`**.
  - Khi `overwrite=True`: nếu `(score, prediction, threshold, current_interest_shortfall)` không đổi trong tolerance `1e-12`, **giữ nguyên `scored_at`**; nếu có đổi, ghi bản ghi cũ vào bảng `score_revisions` trước khi cập nhật `scores`.
  - Xử lý AB-BA deadlock: `workers/alerts.py` dùng cùng thứ tự khóa hoặc transaction isolation nhất quán với `workers/scoring.py`.
  - `resolve_active_model()` không giữ `state.model_lock` trong lúc chạy truy vấn SQL Server; `state.models` dùng LRU tối đa 8 entries.

### Nhóm C — Nghiệp vụ Tài chính–Kế toán, Peer, Altman & Phân tích

- **`INV-10` (Strict Unambiguous Number Parsing — Zero 1,000x Corruption):**
  - Dùng chung một module `frontend/src/lib/number-input.ts` cho cả Statement Scoring (`#/scoring`) và US Bankruptcy Workbench (`#/bankruptcy`):
    - Hợp lệ: số nguyên (`1500`), số phân nhóm nghìn vi-VN (`1.500`, `12.345.678`, `1.234,56`), số thập phân dùng dấu phẩy (`0,5`, `-2,5`, `(2,5)`).
    - **Từ chối ngay (trả `NaN`/`null` kèm thông báo lỗi rõ ràng):** `"0.500"`, `"1.50"`, `"1000.500"`, `"(2.50)"`, `"1.2345"` (mọi trường hợp dùng dấu `.` sai quy tắc nhóm 3 chữ số với phần nguyên ≥ 1).
- **`INV-11` (Strict Non-Financial Isolation & Historical Exchange Parity):**
  - `load_universe.py` chỉ tính `reported_ratios` cho `entity_type == "non_financial"`.
  - `companies/service.py:_peers()` và `portfolio/service.py:_size_groups()` **bắt buộc** lọc `entity_type == "non_financial"` và dùng chung `fiscal_exchange()` (`RD-003`).
  - `workers/scoring.py` đếm riêng `ineligible_entity` cho DN tài chính (`bank`/`insurance`/`securities`/`unknown`), không báo thành `errors`.
- **`INV-12` (Outlier-Resistant Peer Benchmarks & Clean Altman Z″):**
  - `PeerMetric` trả thêm `peer_median` (bên cạnh `peer_average` đã Winsorize hoặc giữ nguyên với nhãn rõ ràng); UI & PDF hiển thị **Trung vị nhóm (`peer_median`)** làm chuẩn đối chiếu chính để không bị phá hỏng bởi ngoại lai như `PTC (+81.425%)` hay `SVN (111,8x)`.
  - `altman_z()`: dùng tổng vốn chủ bao gồm lợi ích cổ đông không kiểm soát riêng (`total_equity = equity + separate_nci`) khi có trên BCTC hợp nhất; khi `liabilities < 0.01 * total_assets`, gắn cờ `near_zero_liabilities` (không để Z″=2.233 gây hiểu nhầm trên biểu đồ).
  - Bổ sung bộ cờ tất định **VN Statutory Distress Flags (`vn_regulatory_flags`)** theo Khoản 1 Điều 120 Nghị định 155/2020/NĐ-CP tính trực tiếp từ `reported_financials`: `negative_equity`, `accumulated_loss`, `consecutive_losses_2y`, `consecutive_losses_3y`.
- **`INV-13` (Consistent Risk Scale, Accounting Signal & Clean Explanations):**
  - Mọi nơi hiển thị score chưa hiệu chuẩn (`calibrated=False`) dùng thang **`0,000–1,000`** (3–4 chữ số thập phân), **cấm dùng `%`**.
  - `ScoringResult` (Custom Scoring) sử dụng chung 3 bậc `low / medium / high` với `riskLevel(score, threshold)` và hiển thị đồng bộ `current_interest_shortfall` + `model_version` + `threshold` + `calibrated`.
  - Bảng `scores` lưu thêm `current_interest_shortfall: BIT NULL`; Dashboard, Company Profile, Watchlist, Alerts và Company PDF hiển thị rõ trạng thái này (kèm cảnh báo rõ nếu `prediction=1` mà `current_interest_shortfall=False` trong giai đoạn chuyển tiếp ML v1, hoặc triệt tiêu hoàn toàn ở ML v2/v3 gated).
  - `explanations.py` / `format.ts` / `pdf.py`: **cấm** hiển thị chuỗi thô `missingindicator_*`; dịch sang tiếng Việt có nghĩa (chỉ hiện khi feature thực sự thiếu) hoặc gom rõ trong nhóm *"Ảnh hưởng do thiếu dữ liệu"*.
  - `CompanyService.score_breakdown()` hỗ trợ tái tạo SHAP on-the-fly bằng `ScoringService.reproduce_contributions` (tương tự `ReportingService.company()`) để giao diện web và PDF đồng nhất 100%.
  - **Company PDF (`RD-002`):** In bắt buộc trong header/summary và footer: `model_version`, `threshold`, `calibrated`, `target_definition`, thời điểm tạo theo `UTC` (và giờ VN), disclaimer đầy đủ (`retrospective research, not point-in-time backtest`), không dùng `_percent()` chặn `>99,9%` cho các tỷ số không bị chặn trên.

### Nhóm D — Watchlist, Alerts, Reports & UX Workflow

- **`INV-14` (Read-Only Watchlist GET & Same-Basis Comparisons):**
  - `GET /api/v1/watchlists/{id}` không thay đổi `WatchlistView.last_viewed_at` và không giữ `UPDLOCK` trên `Watchlist`. Thêm `POST /api/v1/watchlists/{id}/ack-view` để cập nhật mốc xem khi người dùng xác nhận.
  - `compare_scores()` chỉ tính `score_delta` khi `latest.model_version == previous.model_version`; khác version trả `score_delta = None, basis_changed = True`.
  - Mọi link mở doanh nghiệp từ Watchlist/Alerts truyền kèm `?year={fiscal_year}`.
- **`INV-15` (Usable Alerts & Collaboration):**
  - `AlertService.acknowledge()` đồng thời đặt `is_read = True`.
  - `risk_level_change` mặc định bắt cả `low → high` và `medium → high`.
  - Cho phép Assign trên alert thuộc rule đã soft-delete (UI kiểm tra cờ `can_assign` từ backend thay vì tra `rules.data`).
  - Khi soft-delete Watchlist, tự động vô hiệu hóa (`is_active = False`) các `AlertRule` gắn với watchlist đó trong cùng transaction (chống rule mồ côi).
  - Thêm `GET /api/v1/users/assignable` cho `analyst`/`admin` (chỉ trả `id, full_name, role` của user `is_active=True`); UI thay input `#ID` bằng combobox chọn theo tên.
  - `Reports` API trả thêm `ticker`, `fiscal_year`, `watchlist_id`, `file_available: bool`; UI ẩn/vô hiệu hóa nút tải khi file đã quá hạn xóa (>30 ngày).
  - Market Analytics `"Tín hiệu trái chiều"` lọc **2 chiều**: `(ML=high & Altman=safe) OR (ML!=high & Altman=distress)`.
  - Frontend thêm cảnh báo trước hết hạn JWT (ví dụ còn 2 phút) hoặc lưu nháp cục bộ (session draft) cho biểu mẫu nhập tay để không mất dữ liệu sau 15 phút.

### Nhóm E — Giải quyết 2 Bài toán ML (`HOSE/HNX Distress` vs `US Bankruptcy Lab`)

- **`INV-16` (Single-Lineage `release/runtime/` & Honest Model Metrics):**
  - `release/runtime/financial_distress_model.joblib`, `run_summary.json`, `scoring_dataset.csv` và `checksums.sha256` phải xuất phát từ **cùng 1 run duy nhất**, không bao giờ trộn ML v1 với ML v2.
  - `install_release.py` lưu đầy đủ `selected_test_metrics`, `baseline_delta_AP`, `baseline_delta_F2`, `conditional_metrics`, `calibrated`, `limitations` vào `ModelVersion.metrics`.
- **`INV-17` (Phase 4 — HOSE/HNX v3 Clean Two-Stage Distress Pipeline):**
  - Định nghĩa EBIT chuẩn VAS: `ebit_vas = pretax_income + normalized_interest_expense` (kiểm chứng độ phủ & đối chiếu mẫu `B02-DN`).
  - Huấn luyện tách biệt 2 mô hình temporal split (không rò rỉ tương lai, embargo ≥ 1 năm, lag masking hợp lệ):
    1. **Stage 1 — Onset EWS (`y_onset = bad_{t+1}` trên tập `bad_t == 0`)**
    2. **Stage 2 — Continuation Risk (`y_cont = bad_{t+1}` trên tập `bad_t == 1`)**
  - Cả hai phải được đối chứng trên cùng test set với baseline kế toán (`(interest - ebit_vas)/assets` và Altman $Z''$) + bootstrap 2.000 lần theo `ticker`; nếu mô hình ML không cải thiện AP/Brier có ý nghĩa so với baseline đơn giản, **bắt buộc ghi nhận trung thực và không ép promote**.
  - Nếu triển khai xác suất (`calibrated=True`), bắt buộc fit calibrator trên tập validation/cross-fit riêng và chứng minh giảm Brier/ECE trên test.
- **`INV-18` (Production US Bankruptcy Workbench — First-Class, Honest & Properly Scoped):**
  - **Bật mặc định ở Production** cho tất cả vai trò đã đăng nhập (`viewer`, `analyst`, `admin`) với nhóm điều hướng tách bạch **`Dự báo phá sản (US)`** (ngang hàng nhóm **`Kiệt quệ tài chính (VN)`**).
  - **Khóa phạm vi thị trường trung thực:** Xóa tùy chọn `Việt Nam · thử nghiệm`; `BankruptcyRequest` khóa `market: Literal["US"] = "US"` và hiển thị link chuyển nhanh sang `#/scoring` cho người dùng cần phân tích doanh nghiệp Việt Nam.
  - **Validation chặt chẽ:** `@field_validator('report_year')` kiểm tra `1999 <= v <= date.today().year` động tại runtime; thực thi `nonnegative: true` cho cả 8 biến (`X2, X3, X5, X8, X10, X11, X14, X17`), `X10 > 0`, `X1 <= X10`, `X14 <= X17`, `X5 <= X1`; kiểm tra nhất quán với dung sai hợp lý hoặc tự tính các trường phụ thuộc rõ ràng trên UI.
  - **Năng lực Production đầy đủ cho End-User:**
    1. `POST /api/v1/bankruptcy/predict`: trả điểm ML, `prediction`, `threshold_used`, `model_version`, `artifact_sha256`, `calibrated`, SHAP `contributions` **KÈM theo `altman_z_1968`** (5 thành phần chuẩn Mỹ + vùng `distress < 1.81 / grey / safe > 2.99`) và `assessment_id` khi `save_history=True`.
    2. `POST /api/v1/bankruptcy/predict/batch`: nhận CSV/JSON tối đa **200 hồ sơ/request**, trả kết quả hoặc lỗi theo từng `row_id` giữ nguyên thứ tự (không bỏ qua im lặng).
    3. `GET /api/v1/bankruptcy/assessments` & `DELETE /api/v1/bankruptcy/assessments/{id}`: lưu/tra cứu/xóa lịch sử phân tích cá nhân trong bảng `bankruptcy_assessments` (chủ sở hữu xem/xóa của mình, admin xem được toàn bộ, không lộ raw financials trong `audit_logs`, không trộn vào `scores` HOSE/HNX).
    4. `POST /api/v1/reports/bankruptcy/{assessment_id}`: xuất **PDF báo cáo dự báo phá sản US** (lưu trong `reports` với `report_type='bankruptcy'`, in đầy đủ `model_version`, `threshold`, `artifact_sha256`, `calibrated`, `Altman Z (1968)`, biểu đồ SHAP, bảng đánh giá gồm `unseen_companies`, múi giờ `UTC`, và disclaimer rõ ràng).
  - **Minh bạch OpenAPI & Hiệu năng:** `BankruptcyInfo` thay toàn bộ `dict` thô bằng Pydantic models có kiểu rõ ràng (`BankruptcyExample`, `BankruptcyMetrics`, `BankruptcySplit`), đồng bộ qua `generated-api.ts`; UI `bankruptcy.tsx` hiển thị bắt buộc khối so sánh song song **`Toàn bộ tập test (82,2% DN đã thấy)` vs `DN chưa từng thấy (unseen_companies)`**.
  - **An toàn vận hành:** `bankruptcy/service.py` đọc `metrics.json` với `encoding='utf-8'`, log đầy đủ exception trước khi trả `503`, xác minh SHA-256 trên cùng file descriptor trước `joblib.load()`, quản trị phiên bản qua `model_versions(model_family='us_bankruptcy')`.
- **`INV-19` (Phase 5 — Production Upgrade `us_bankruptcy_ratio_v2`: Scale-Invariant Ratios + Unseen Generalization + Altman Z 1968 Benchmark):**
  - Pipeline `research/bankruptcy/train_ratios.py` chuyển `X1–X18` thành bộ **tỷ số tài chính bất biến quy mô** (gồm 5 tỷ số Altman Z 1968 + thanh khoản/đòn bẩy/sinh lời, loại bỏ 4 cột cộng tuyến thừa), thỏa bất biến toán học **`abs(predict(k * X) - predict(X)) < 1e-12`** với mọi hệ số quy đổi đơn vị `k ∈ {0.001, 1, 25, 1000, 25e9}` (cho phép người dùng nhập BCTC Mỹ bằng USD, nghìn USD, triệu USD hay tỷ USD đồng nhất mà không còn sụp điểm!).
  - Tối ưu & đánh giá bắt buộc trên **cả temporal split (`2016–2018`) lẫn tập `unseen_companies` tách rời công ty**, đối chứng trực tiếp với **Altman Z (1968)** và mô hình raw-level v1, áp dụng out-of-fold calibration (chứng minh Brier/ECE trước khi đặt `calibrated=True`), và đóng gói artifact sẵn sàng đăng ký vào `model_versions(model_family='us_bankruptcy')` để promote lên Production sau khi Human Owner duyệt metric.
- **`INV-20` (Zero-Mock / Zero-Skip Test Integrity):**
  - Mọi kiểm thử mới và sửa đổi phải tuân thủ tuyệt đối [`07-VERIFICATION-AND-ANTI-FAKE-GATES.md`](./07-VERIFICATION-AND-ANTI-FAKE-GATES.md): 0 silent skip, 0 SQLite giả SQL Server cho test DB, 0 Redis dict-mock, 0 test đảo ngược bảo vệ bug, có Playwright browser E2E thật cho luồng trọng yếu.

---

## 3. Non-Goals (Cấm Agent tự ý thực hiện)

1. **Không** cố gắng lấy dữ liệu HOSE/HNX để chấm bằng mô hình US Bankruptcy (kể cả sau khi chuyển tỷ số) khi chưa có tập nhãn vỡ nợ/hủy niêm yết Việt Nam được xác minh độc lập.
2. **Không** thay thế SQL Server 2022 bằng PostgreSQL/SQLite hoặc đổi kiến trúc Docker Compose sang Kubernetes/microservices.
3. **Không** thêm tính năng lấy dữ liệu thị trường realtime (giá cổ phiếu/vốn hóa hằng ngày từ API bên ngoài) trong phạm vi refactor này.
4. **Không** tự ý sửa nội dung tài liệu khóa luận Word hay publish/push/merge nhánh Git.
5. **Không** đổi giao diện toàn bộ ứng dụng (rebranding/redesign layout); chỉ chỉnh đúng các thành phần, nhãn, nút, điều hướng và biểu đồ phục vụ `INV-01`..`INV-20`.
