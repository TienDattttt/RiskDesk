# Báo cáo Audit Toàn Diện Nghiệp Vụ, Phân Quyền & An Toàn Hệ Thống RiskDesk (`2026-12-04`)

> **Snapshot được kiểm toán:**
> - **Repository:** `d:\KiCuoiCung\DATN\financial_distress`
> - **Branch:** `codex/bankruptcy-prediction`
> - **HEAD:** `1e750e5e3177f55878323717dc1457109f17ca72` (cùng trạng thái working tree hiện hành của đợt refactor Phases 0–5)
> - **Phạm vi:** Rà soát toàn bộ Backend (`backend/app/modules/*`, `core/`, `api/`, `db/`, `workers/`, `alembic/`) và Frontend (`frontend/src/pages/*`, `components/*`, `lib/*`, `App.tsx`) theo 5 luồng nghiệp vụ độc lập.

---

## 1. Tóm tắt các Lỗi Nghiệp Vụ Trọng Yếu (P1) — Người dùng phản ánh & Phát hiện bổ sung

| ID | Mức độ | Mảng | Mô tả ngắn | Bằng chứng `file:line` |
|---|---|---|---|---|
| **AUTH-01** | **P1** | Auth / Admin | Admin nhập và biết mật khẩu plaintext khi tạo tài khoản cho user, không có luồng Invite/Kích hoạt, không có `must_change_password`, và Frontend **không có bất kỳ UI nào cho Đổi mật khẩu** dù backend có `POST /auth/change-password`. | `backend/app/modules/admin/schemas.py:14-20`, `backend/app/modules/admin/service.py:92-100`, `frontend/src/pages/admin.tsx:508,538-556`, `frontend/src/App.tsx:102-110` |
| **AUTH-02** | **P1** | Auth / Recovery | **Bế tắc khôi phục tài khoản:** Hoàn toàn thiếu chức năng Quên mật khẩu / Đặt lại mật khẩu (`forgot-password`, `reset-password`), không có SMTP/mailer, Admin bị chặn sửa mật khẩu (`422`), không sửa được email, không có CLI reset → quên mật khẩu là mất vĩnh viễn tài khoản và email. | `backend/app/modules/auth/router.py:16-89`, `backend/app/modules/admin/schemas.py:23-26`, `frontend/src/components/workspace-dialogs.tsx:11-102` |
| **AUTH-03** | **P1** | Audit / Security | Thiếu audit log cho `POST /auth/change-password`, `POST /auth/logout`, `client_ip` trên login thành công, và `202` enqueue job batch scoring; `alerts` & `screening` thiếu `@audit_action(..., failures_only=True)`. | `backend/app/modules/auth/router.py:77-89`, `backend/app/modules/audit/middleware.py:75-77`, `backend/app/modules/admin/router.py:90-111`, `backend/app/modules/alerts/router.py`, `backend/app/modules/screening/router.py` |
| **AUTH-04** | **P1** | Auth / Concurrency | `POST /auth/change-password` không có rate limit và chạy bcrypt (`verify_password` + `hash_password`) bên trong khóa độc quyền toàn cục `USER_CHANGES_LOCK` (`sp_getapplock`). | `backend/app/modules/auth/router.py:85-89`, `backend/app/modules/auth/service.py:42-52` |
| **OWN-01** | **P1** | Watchlist | **Rò rỉ Watchlist chéo tài khoản sang Admin (đúng bug người dùng báo):** `WatchlistService.list_watchlists()` và `_watchlist()` bỏ qua lọc `owner_id == self.user.id` khi `role == "admin"`. Admin nhìn thấy danh sách & ghi chú riêng của Analyst trong bảng chính và KPI của mình, thậm chí có thể xuất Excel danh sách của người khác (`POST /reports/watchlist/{id}`). | `backend/app/modules/watchlist/service.py:117-118,267-268,377`, `backend/app/modules/reporting/service.py:86-106`, `frontend/src/pages/watchlists.tsx:90-131,249-256` |
| **OWN-02** | **P1** | Watchlist | Luồng `assigned_to` ("Người phụ trách") bị gãy: cho phép giao cho `viewer` (người bị cấm xem watchlist), còn `analyst` được giao cũng không thể xem hay cập nhật trạng thái/ghi chú item được giao (`404`). | `backend/app/modules/users/router.py:29-32`, `backend/app/modules/watchlist/service.py:114-141,338-340` |
| **OWN-03** | **P1** | Reports | `ReportingService.list()` bỏ qua lọc `generated_by == user.id` cho `admin`, trộn lịch sử báo cáo (kèm `display_name` hồ sơ phá sản riêng) vào bảng của Admin trong khi `download()` trả `404`. | `backend/app/modules/reporting/service.py:146-170`, `frontend/src/pages/reports.tsx:64,164-166` |
| **OWN-04** | **P1** | Alerts / RBAC | Hạ cấp `analyst → viewer` để lại các `AlertRule` vẫn đang chạy ngầm (`evaluator.py` không lọc `User.role`), không ai (kể cả `viewer` hay `admin`) có thể tắt hoặc xóa. | `backend/app/modules/admin/service.py:111-139`, `backend/app/modules/alerts/evaluator.py:94-99`, `backend/app/modules/alerts/service.py:63-72` |
| **AUD-01 / FE-01** | **P1** | Scoring / Privacy | Bản nháp số liệu BCTC và tỷ số trong `#/scoring` lưu vào `sessionStorage` bằng key dùng chung (`riskdesk:draft:statements`, `riskdesk:draft:ratios`), **không xóa khi logout hay hết phiên** → User đăng nhập sau nhìn thấy số liệu của User trước. | `frontend/src/components/statement-scoring.tsx:15,158-162`, `frontend/src/pages/scoring.tsx:45,127-131`, `frontend/src/lib/api.ts:104-111` |
| **FE-02** | **P1** | Auth UX / Session | Logout ở Frontend chỉ gọi `setSession(null)` **sau** `await api('/auth/logout')`. Nếu Redis lỗi `503` hoặc mất mạng, người dùng bị kẹt ở trạng thái đăng nhập trên trình duyệt. | `frontend/src/App.tsx:102-106`, `backend/app/modules/auth/router.py:77-82` |
| **FE-05** | **P1** | Role UX | `viewer` vẫn thấy mục `"Danh sách theo dõi"` ở sidebar và link `"Danh sách theo dõi · Excel"` ở `#/reports`, bấm vào gặp trang trống hoàn toàn không giải thích (do backend trả `[]` / `404`). | `frontend/src/App.tsx:46-50`, `frontend/src/pages/reports.tsx:95`, `backend/app/modules/watchlist/service.py:114-115,167-168` |
| **AUD-02** | **P1** | Model Risk / Inference | Endpoint `/api/v1/inference/predict?model_version_id=<us_id>` không kiểm tra `model_family == 'vn_distress'`, cho phép nạp model `us_bankruptcy` chạy qua API VN và bỏ qua toàn bộ ràng buộc kế toán Mỹ & cảnh báo nghiên cứu. | `backend/app/modules/inference/router.py:47-57`, `backend/app/modules/model_versions/registry.py:44-83` |
| **AUD-03** | **P1** | Workers / Scoring | Chạy shadow trên staging `v2` tạo dòng `run_purpose='shadow'`. Sau khi promote `v2`, chạy batch scoring với mặc định `overwrite=False` lại bỏ qua toàn bộ dòng shadow khiến `v2` không có điểm production; ngược lại chạy shadow với `overwrite=True` trên `v1` archived làm ghi đè mất lịch sử production của `v1`. | `backend/app/workers/scoring.py:131-157,195,258` |
| **AUD-04** | **P1** | Bankruptcy PDF | Xuất PDF cho đánh giá phá sản lịch sử (`v1`) sau khi model mới (`v2`) được promote lại gắn bảng metrics của `v2` vào báo cáo ghi phiên bản `v1`. | `backend/app/modules/reporting/router.py:70-80`, `backend/app/modules/reporting/service.py:122-144`, `backend/app/modules/reporting/pdf.py:350-419` |
| **AUD-05** | **P1** | VN Ratio Scoring | Tab `"Chỉ số có sẵn"` dùng `parseFilterValue` thay vì `parseStrictViNumber`, khiến chuỗi `"1.000"` bị hiểu thành `1` (sai lệch 1.000 lần) và từ chối `"1.234,5"`. | `frontend/src/pages/scoring.tsx:66,166,195`, `frontend/src/lib/screening.ts:14-21` |
| **AUD-06** | **P1** | Bankruptcy Ownership | `list_assessments` và `get_assessment` cho `admin` đọc toàn bộ hồ sơ `X1..X18` riêng của mọi user (không có audit log và trộn lẫn không cột chủ sở hữu trên UI), trong khi `delete` & PDF lại chặn `404`. | `backend/app/modules/bankruptcy/service.py:243-296`, `frontend/src/pages/bankruptcy.tsx:656-727` |
| **FIN-F01** | **P1** | Company Profile | Đảo dấu `EBIT < Chi phí lãi vay` và biểu đồ cột trên Frontend do `reported_financials.interest_expense` lưu số âm mà UI không chuẩn hóa dấu trước khi so sánh/vẽ. | `frontend/src/components/company/CompanyCharts.tsx:199-211,256-261`, `frontend/src/pages/company-profile.tsx:40-46` |
| **FIN-F02** | **P1** | Decree 155 | Cảnh báo Nghị định 155/2020/NĐ-CP trên `CompanyProfile`, `Compare` và CSV export luôn dùng năm mới nhất trong DB thay vì năm tài chính người dùng đang chọn (rò rỉ dữ liệu tương lai / sai kỳ). | `frontend/src/pages/company-profile.tsx:55-57,169-175`, `frontend/src/pages/compare.tsx:92-100,232-238`, `backend/app/modules/analytics/service.py:178-202` |
| **FIN-F03** | **P1** | Decree 155 | Nhóm tài chính (`bank`/`insurance`/`securities`) bị bỏ qua âm thầm trong `regulatory.py` nên Compare hiển thị nhãn xanh `"Không có"` (false negative); tham số `years=2` làm gãy kiểm tra lỗ 3 năm liên tiếp. | `backend/app/modules/analytics/regulatory.py:17,23-67`, `frontend/src/pages/compare.tsx:62-69,331-333,422-425` |
| **FIN-F04** | **P1** | Dashboard → Screening | Thẻ KPI `"Thoát vùng Cao"` trên Dashboard điều hướng tới `#/screening?year=...&from_risk_level=high` mà thiếu lọc mức rủi ro hiện tại, khiến màn hình Sàng lọc trả về cả doanh nghiệp vẫn đang ở vùng Cao và chưa chấm điểm. | `frontend/src/pages/dashboard.tsx:328-336`, `backend/app/modules/screening/service.py:269-279` |
| **FIN-F05** | **P1** | Analytics Heatmap | Chọn sàn `HOSE` hoặc `HNX` trên `/analytics` khiến backend lọc bỏ sàn còn lại khỏi `exchange_history`, làm heatmap hiển thị sai `"Chưa có dự báo"` (`—`) và khóa chuyển sàn. | `backend/app/modules/analytics/service.py:141-142`, `frontend/src/components/market/ExchangeHeatmap.tsx:60-89` |

---

## 2. Các Lỗi Trung Bình & Nhỏ Đã Xác Nhận (P2 / P3)

- **AUTH-05 (P2):** `TRUSTED_PROXIES=[]` mặc định sau Nginx (`compose.yaml`) gộp toàn bộ user vào 1 bucket rate-limit IP và ghi IP container Nginx vào `audit_logs`.
- **AUTH-06 / FE-08 (P2):** `AUDIT_ACTION_LABELS` lệch 4 khóa (`admin.audit.list` vs `admin.audit_log.list`, `admin.model.*` vs `admin.model_version.*`), thiếu nhãn cho 19+ action, ô tìm action gợi ý tiếng Việt cho phép lọc chính xác mã tiếng Anh, dropdown `entity_type` thiếu `endpoint`/`job`, và UI thiếu bộ lọc `user_id`.
- **AUTH-07 (P2):** `validate_password` chỉ đếm byte UTF-8 (`8..72`), chấp nhận mật khẩu 3–4 ký tự có dấu (`"é"*4`, `"ếếế"`) hoặc 2 emoji, và validation ở `admin.tsx` lệch với backend & `workspace-dialogs.tsx`.
- **AUTH-09 (P2):** Thiếu `/users/me`, `full_name` và `email` không thể cập nhật sau khi tạo.
- **AUTH-10 / FE-07 (P2):** `change-password` trả `401` khi sai mật khẩu hiện tại (kích hoạt auto-logout của interceptor); boot ứng dụng không kiểm tra `GET /auth/me`.
- **AUTH-11 (P2):** Rate-limit auth fail-open khi Redis sập trong khi xác thực JWT fail-closed (`503`); bucket `login-email` theo email toàn cục tạo lỗ hổng DoS khóa tài khoản từ 1 IP lạ.
- **AUTH-13 / FE-06 / FE-09 / FE-10 (P2/P3):** Không reset `location.hash` khi logout; thiếu mã lỗi `429` trong `api.ts`; thiếu xác nhận khi chạy batch scoring `overwrite=true` hoặc tự hạ cấp/tự khóa admin; audit log ghi nhận no-op `PATCH/DELETE/reactivate`; thiếu DB `CHECK` constraint cho `users.role` và `model_versions.stage`; `company/analytics` lệch `422` vs `404` với mã ticker không hợp lệ (`FIN-F12`).
- **OWN-05..10 (P2/P3):** Sửa tên watchlist làm các KPI về `0` tạm thời (`F-06`); điều kiện alert hiển thị `≥` trong khi evaluator chạy `>` (`F-07`); đếm/gán cảnh báo watchlist bỏ qua `AlertRule.watchlist_id` (`F-08`); user bị vô hiệu hóa được giao việc gây lỗi ẩn `422` khi sửa item/alert (`F-09`); gán lại alert đã acknowledged & spam audit log no-op (`F-10`); thiếu `DELETE /reports/{id}` & `PATCH /screening/views/{id}` (`F-13`); metadata report thiếu `fiscal_year` và `display_name` (`F-15`).
- **AUD-07..11 (P2/P3):** `load_startup_model` có thể crash khi thiếu file bootstrap; thiếu rate limit trên `/inference/predict*` và `/bankruptcy/predict*`; lịch sử bankruptcy không lưu `base_value`, `explanation_space`, `data_warnings` và kẹt trang rỗng khi xóa item cuối trang >1; thiếu kiểm tra `cash <= current_assets` phía client và giới hạn dung lượng CSV ở `/bankruptcy`.
- **FIN-F08..13 (P2/P3):** `/analytics` gắn nhãn `"Chưa có điểm"` thay vì `"Ngoài phạm vi"` cho nhóm tài chính (`F-08`); `Bách phân vị thị trường` luôn `—` cho năm quá khứ (`F-09`); `Compare` xử lý không đồng nhất ticker 404 và nối liền đường qua năm thiếu dữ liệu (`F-10`); đối chiếu Quadrant có thể lệch `Score.risk_level` (`F-11`); thiếu `separate_noncontrolling_interest` trong bảng cân đối; `size_bucket` sắp theo alphabet thay vì `small → medium → large`.

---

## 3. Quyết Định Nghiệp Vụ Đã Chốt (ADRs Cho Đợt Khắc Phục Này)

1. **Onboarding & Mật khẩu (Invite-First + Self-Service Recovery):** Admin **không bao giờ** nhập hoặc xem mật khẩu người dùng. Tạo tài khoản sinh ra token mời một lần (`#/activate?token=...`) qua email (nếu cấu hình SMTP) hoặc link bàn giao một lần. Bổ sung đầy đủ luồng **Quên mật khẩu / Đặt lại mật khẩu**, **Hồ sơ cá nhân (`PATCH /users/me`)**, **Đổi mật khẩu UI** (trả `400` khi sai mật khẩu cũ để tránh văng phiên), và **CLI khẩn cấp (`app.db.reset_password`)**.
2. **Cách ly Sở hữu Cá nhân Nghiêm ngặt (Strict Personal Ownership):** Watchlist, Saved Screening, Alert Rule, Report cá nhân, và Bankruptcy Assessment đều **thuộc riêng chủ sở hữu** (`owner_id` / `user_id == current_user.id`) kể cả đối với `admin` — chấm dứt hoàn toàn việc admin thấy lẫn dữ liệu cá nhân của user khác. Riêng giao việc Watchlist (`assigned_to`) chỉ cho phép giao cho `analyst`/`admin` và cung cấp mục `"Được giao cho tôi"` (`GET /watchlists/assigned`) để người được giao xem và cập nhật tiến độ/ghi chú.
3. **Ma trận Phân quyền Role Rõ Ràng (`viewer` / `analyst` / `admin`):**
   - `viewer`: Tra cứu phân tích, sàng lọc (kể cả lưu bộ lọc cá nhân), dự báo thủ công từng doanh nghiệp (VN & US), xem & xác nhận cảnh báo được giao, xuất báo cáo của chính mình. **Cấm** Watchlist, tạo AlertRule, giao việc, và mọi chức năng Quản trị; ẩn menu Watchlist khỏi sidebar và trả `403` nhất quán ở backend.
   - `analyst`: Toàn bộ quyền `viewer` + Watchlist cá nhân, nhận/cập nhật việc được giao trên Watchlist, AlertRule, giao cảnh báo, Batch US Bankruptcy.
   - `admin`: Quản trị tài khoản (invite, cấp lại link mời/reset, sửa vai trò/tên, khóa/mở khóa), Audit Log, Model Registry & Batch Scoring + quyền workspace cá nhân độc lập.

---

## 4. Kết Quả Khắc Phục & Bằng Chứng Kiểm Chứng Thực Tế (`2026-12-05`)

Toàn bộ các lỗi nghiệp vụ ở Mục 1–2 đã được khắc phục theo quy trình TDD (`RED → GREEN`) qua 3 đợt Swarm (`auth-admin`, `ownership-ops`, `scoring-ml`, `analytics-fin`, `frontend-auth-ops`, `frontend-market`, `verifier`) và kiểm chứng lại trên **clean Docker build** (SQL Server 2022 + Redis + Celery + Nginx/React + Playwright):

| Hạng mục kiểm chứng | Lệnh / Phạm vi | Kết quả quan sát |
|---|---|---|
| **Frontend Unit & Build** | `cd frontend && npm test && npm run build` | **`40 passed, 0 failed, 0 skipped`**; `tsc --noEmit && vite build` exit `0` |
| **Backend Regression (Full Suite)** | `run-real-data-e2e.ps1 -BackendRegression -BrowserE2E` (`pytest /workspace/backend/tests`) | **`392 passed, 0 failed, 0 errors, 0 skipped`** (`430.61s`) |
| **Real-Data HTTP OpenAPI E2E** | `backend/tests/real_data_e2e.py` | **Exit `0`**, **`87` OpenAPI operations** phủ `100%`, đối soát `693` DN / `9.895` kỳ BCTC / `8.984` điểm lịch sử / `689` báo cáo / `632` Altman Z″ |
| **Research Bankruptcy Unittest** | `research/bankruptcy/tests` | **`Ran 12 tests in 11.180s`, `OK`**, `0 skipped` |
| **Playwright Browser E2E** | `frontend/e2e` (`admin-users`, `analyst-workflow`, `bankruptcy-workbench`, `business-logic-audit`, `smoke`) | **`5 passed, 0 failed, 0 skipped, 0 flaky`** (`23.5s`) |
| **Live Stack & Migration `0009`** | `docker compose up -d --build --wait` & `GET http://127.0.0.1:8080/ready` | `db-init` exit `0` tại Alembic `0009`; toàn bộ dịch vụ `healthy`; `/ready` trả `status: ready` |
