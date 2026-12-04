# Đặc tả Nghiệp vụ & Hợp đồng Kỹ thuật Khắc phục Lỗi (`2026-12-04`)

> Tài liệu tham chiếu chuẩn cho toàn bộ Swarm Workers. Mọi Worker chỉ chỉnh sửa đúng danh sách tệp được cấp phép và tuân thủ `RED → GREEN` bằng kiểm chứng thật (không mock DB/Redis/Auth/Artifact).

---

## 1. Hợp đồng Schema & Migration (`0009_account_lifecycle_and_constraints.py`)

- `down_revision = "0008"`
- Bảng `users`:
  - `password_set_at: TIMESTAMP nullable=True` (backfill các dòng hiện tại `= created_at`)
  - `must_change_password: BOOLEAN server_default=false() nullable=False`
  - `CHECK (role IN ('admin', 'analyst', 'viewer'))` (`ck_users_role`)
- Bảng `model_versions`:
  - `CHECK (stage IN ('staging', 'production', 'archived'))` (`ck_model_versions_stage`)
- Bảng mới `account_tokens`:
  - `id` (Identity PK), `user_id` (FK `users.id`), `purpose` (`invite` | `password_reset`), `token_hash` (NVARCHAR(64) unique), `expires_at` (TIMESTAMP), `used_at` (TIMESTAMP nullable), `created_by` (FK `users.id` nullable), `created_at` (TIMESTAMP server_default `utc_timestamp()`), index `ix_account_tokens_user_purpose(user_id, purpose, used_at)`.
- Bảng `bankruptcy_assessments`:
  - `base_value: Float(53) nullable=True`
  - `explanation_space: NVARCHAR(32) nullable=True`
  - `data_warnings_json: NVARCHAR() nullable=True` + `CHECK (data_warnings_json IS NULL OR ISJSON(data_warnings_json, VALUE) = 1)`
- Bảng `audit_logs`:
  - Index `ix_audit_logs_user_created(user_id, created_at)`.

---

## 2. Hợp đồng API Auth, Users & Admin

- **Chính sách mật khẩu (`users/schemas.py`):** `len(password) >= 8` ký tự Unicode, `8 <= len(utf8) <= 72`, không chứa `\x00`, không toàn khoảng trắng, `len(set(password)) >= 2`.
- **Admin tạo tài khoản (`POST /api/v1/admin/users`):**
  - Input `UserCreate`: `{ email, role, full_name? }` (`extra="forbid"`, từ chối `password` với `422`).
  - Output `UserProvisioned`: `UserSummary` (có `password_set: bool`, `role: Role`) + `{ invite_token, invite_expires_at, invite_delivery: "email" | "manual_link" }`.
  - Không cho đăng nhập khi `password_set_at is None` (`401`).
- **Cấp lại invite & link đặt lại mật khẩu:**
  - `POST /api/v1/admin/users/{id}/reissue-invite` → `UserProvisioned` (`409` nếu đã đặt mật khẩu hoặc bị khóa).
  - `POST /api/v1/admin/users/{id}/reset-link` → `{ user_id, email, reset_token, expires_at, delivery }` (`409` nếu chưa kích hoạt hoặc bị khóa; Admin không thấy/đặt mật khẩu).
- **Kích hoạt & Quên/Đặt lại mật khẩu (`auth/router.py`):**
  - `POST /api/v1/auth/activate-invite`: `{ token, new_password }` → `200 TokenResponse` (hoặc `400` nếu token sai/hết hạn/đã dùng).
  - `POST /api/v1/auth/forgot-password`: `{ email }` → luôn `200 ForgotPasswordResponse` (`{ message, debug_reset_token }` — `debug_reset_token` chỉ trả khi `env in ("development", "test")` và chưa gửi SMTP).
  - `POST /api/v1/auth/reset-password`: `{ token, new_password }` → `204` (`400` token sai/hết hạn, `422` trùng mật khẩu cũ; tăng `auth_version += 1`).
- **Đổi mật khẩu (`POST /api/v1/auth/change-password`):**
  - Rate-limit 5/min theo `user.id` + 10/min theo `client_ip` (`fail_closed=True`).
  - Verify `current_password` và hash `new_password` **bên ngoài** lock; dùng khóa theo user `f"user_change:{user.id}"`.
  - Sai `current_password` trả **`400`** (không trả `401` để tránh interceptor văng phiên). Trùng mật khẩu cũ trả `422`. Ghi `@audit_action("auth.change_password")`.
- **Sửa hồ sơ & Sửa user:**
  - `PATCH /api/v1/users/me`: `{ full_name }` (`require_role("viewer", "analyst", "admin")`) → `UserInfo`.
  - `PATCH /api/v1/admin/users/{id}`: `{ role?, full_name? }` (ít nhất 1 trường, cấm `password`/`is_active`). Bỏ qua ghi audit & tăng `auth_version` nếu không có thay đổi thực tế. Khi chuyển `role="viewer"` hoặc `is_active=False`, tắt toàn bộ `AlertRule` của user đó (`is_active=False`) trong cùng transaction.
- **Rate limit & Audit:**
  - `enforce_rate_limit(..., fail_closed=True)` cho mọi endpoint auth; bucket email đăng nhập dùng `(client_ip, email)`.
  - `POST /auth/logout` dùng `@audit_action("auth.logout")`; `login` thành công ghi nhận `client_ip`; `POST /admin/jobs/batch-scoring` ghi audit `202` và kiểm tra có model `production` `vn_distress` trước khi nhận job (`409` nếu thiếu).
  - `GET /api/v1/users/assignable` chỉ trả user `is_active=True` và `role IN ('analyst', 'admin')`.

---

## 3. Hợp đồng Nghiệp vụ Watchlist, Alerts, Reports, Screening & ML/Analytics

- **Watchlist (`watchlist/router.py`, `service.py`):**
  - Mọi endpoint `/api/v1/watchlists*` dùng `require_role("analyst", "admin")` (`viewer` nhận `403`).
  - `list_watchlists` & `_watchlist` luôn lọc `Watchlist.owner_id == self.user.id` (kể cả `admin`).
  - Thêm `GET /api/v1/watchlists/assigned` trả các item được giao cho `self.user.id`. `update_item` cho phép `assigned_to == self.user.id` sửa `status` và `note` (`403` nếu đổi `assigned_to`).
  - `PATCH /watchlists/{id}` trả đầy đủ thống kê `item_count`, `high_risk_count`, `medium_risk_count`, `low_risk_count`, `unread_alert_count`.
  - Truy vấn cảnh báo watchlist lọc `or_(AlertRule.watchlist_id.is_(None), AlertRule.watchlist_id == WatchlistItem.watchlist_id)`.
- **Alerts (`alerts/*`):**
  - `evaluator.py` lọc `User.is_active == true(), User.role.in_(("analyst", "admin"))`.
  - `RuleResponse` thêm `watchlist_deleted: bool`, `watchlist_name: str | None`. `patch_rule` chặn bật lại rule thuộc watchlist đã xóa (`409`).
  - `AlertService.assign` chặn giao cho `viewer`/inactive (`422`) và chặn giao lại alert đã `acknowledged` (`409`). `mark_read`/`acknowledge` không ghi trùng audit khi idempotent. Toàn bộ router có `@audit_action(..., failures_only=True)`.
- **Reports & Screening (`reporting/*`, `screening/*`):**
  - Dùng `require_role("viewer", "analyst", "admin")` cho route chung và `require_role("analyst", "admin")` cho `POST /reports/watchlist/{id}`.
  - `ReportingService.list()` luôn lọc `Report.generated_by == self.user.id`. Thêm `DELETE /api/v1/reports/{id}` (owner-only).
  - Bankruptcy PDF tra `ModelVersion` đúng `row.model_version` để in metrics chính xác và in thêm `data_warnings`. Screening/Watchlist report lưu `fiscal_year` / `display_name`.
  - `GET /api/v1/screening` hỗ trợ `transition=entered_high | improved_from_high` khớp 1-1 với `/portfolio/transitions`. Thêm `PATCH /api/v1/screening/views/{id}`.
- **Inference, Bankruptcy, Workers (`inference/*`, `bankruptcy/*`, `workers/scoring.py`, `model_versions/*`, `main.py`):**
  - Tách cứng `model_family`: `inference` chỉ nhận `vn_distress` (`422` nếu khác), `bankruptcy` chỉ nhận `us_bankruptcy`. Rate-limit cho các endpoint predict/batch.
  - `BankruptcyAssessment` (`list`, `get`, `delete`) luôn lọc `user_id == current_user.id` (kể cả `admin`), lưu và trả đủ `base_value`, `explanation_space`, `data_warnings`.
  - `workers/scoring.py`: load model ngoài DB lock; `run_purpose == "production"` ghi đè dòng `shadow` kể cả khi `overwrite=False`; `run_purpose == "shadow"` **không bao giờ** ghi đè dòng `production`; backfill `breakdown` khi `overwrite=True` và `row.breakdown is None`; reset các bộ đếm và ghi `error_code` khi fail.
- **Analytics & Companies (`analytics/*`, `companies/*`, `portfolio/service.py`):**
  - `RegulatoryFlags` thêm `status: "evaluated" | "excluded_financial" | "insufficient_data"` và `evaluated_year`. `GET /analytics/companies/{ticker}` nhận optional `year`, load `>= max(years, 3)` năm để không gãy kiểm tra lỗ 3 năm, và gắn `regulatory_flags` theo từng năm trong `history`.
  - `AnalyticsService` luôn điền đủ `HOSE` và `HNX` vào `exchange_history` bất kể bộ lọc `exchange`; `AnalyticsCompanyPoint` thêm `entity_type` và `altman_status`.
  - `GET /companies/{ticker}` nhận optional `year` để trả `percentile` đúng năm lịch sử; ticker sai định dạng trên `/analytics/companies/{ticker}` trả `404` nhất quán; `size_bucket` xếp `small → medium → large`.
