# Báo cáo Kiểm toán Hậu Refactor — RiskDesk (`2026-12-04`)

> **Phạm vi:** Đánh giá trạng thái đóng lỗi và kết quả kiểm chứng toàn hệ thống sau khi hoàn tất Kế hoạch Refactor Phases 0–5 (`T-001`–`T-024`) theo [`refactor-docs/01-AUDIT-VERIFICATION.md`](../../../refactor-docs/01-AUDIT-VERIFICATION.md) và [`refactor-docs/07-VERIFICATION-AND-ANTI-FAKE-GATES.md`](../../../refactor-docs/07-VERIFICATION-AND-ANTI-FAKE-GATES.md).  
> **Tính toàn vẹn tài liệu gốc:** [`docs/audit/reports/2026-12-03-riskdesk-initial.md`](2026-12-03-riskdesk-initial.md) được giữ nguyên văn không chỉnh sửa.

---

## 1. Kết luận Tổng quan

1. **Hoàn tất kỹ thuật & kiểm chứng tích hợp thật (Zero-Skip, Zero-Fake):** Toàn bộ bộ kiểm thử hậu refactor đã chạy pass `100%` trên stack thật (**SQL Server 2022 + Redis + Celery Worker/Beat + MLflow + Nginx/React + Playwright**):
   - Backend Pytest (`backend/tests`): **`309 passed, 0 failed, 0 errors, 0 skipped`** trong `312.47s` ([`artifacts/phase5/backend-regressions.xml`](../../../artifacts/phase5/backend-regressions.xml)).
   - Real-Data E2E (`backend/tests/real_data_e2e.py`): exit `0`, xác minh **`76` OpenAPI operations** qua HTTP thật cùng dữ liệu HOSE/HNX (`693 companies, 9895 financial rows, 8984 historical scores`; `689 reports, 632 Altman Z″ observations, FPT 3.6379`).
   - Research Bankruptcy Unittest (`research/bankruptcy/tests`): **`Ran 12 tests in 9.662s`, `OK`**, `0 skipped`.
   - Research Distress v3 & US Ratio v2 (`research/distress_v3/tests` + `research/bankruptcy/tests/test_ratios.py`): **`6 passed, 0 failed, 0 skipped`** trong `19.59s`.
   - Frontend (`frontend/`): `npm test` **`18 passed, 0 failed, 0 skipped`**; `npm run build` (`tsc --noEmit && vite build`) exit `0`; Playwright E2E **`4 passed, 0 failed, 0 skipped, 0 flaky`** trong `15.3s` ([`artifacts/phase5/playwright-report.json`](../../../artifacts/phase5/playwright-report.json)).
   - Quét chống gian lận test (`GATE-03`): **`0` vi phạm** mock/skip/shim/hardcode trong diff và các file test mới.

2. **Kỷ luật Model Risk — Không promote mô hình dưới ngưỡng (Honest Gate):**
   - Pipeline **`research/distress_v3`** (`T-022`) đã tách chuẩn `ebit_vas = pretax_income + normalized_interest` (Thông tư 200) khỏi `is_ebit` của vendor và tách riêng hai bài toán `onset` vs `continuation` trên dữ liệu parquet HOSE/HNX thật ([`artifacts/distress-v3-20261203T223253Z/report.md`](../../../artifacts/distress-v3-20261203T223253Z/report.md)). Cả hai mô hình đều chưa vượt ngưỡng thăng hạng thống kê so với baseline kế toán (`interest_ebit_vas_gap_to_assets`), nên được khóa trung thực ở trạng thái **`research_only_below_gate`** thay vì đưa lên production.
   - Pipeline **`us_bankruptcy_ratio_v2`** (`T-023`, [`research/bankruptcy/ratios.py`](../../../research/bankruptcy/ratios.py) & [`research/bankruptcy/train_ratios.py`](../../../research/bankruptcy/train_ratios.py)) đã được kiểm chứng bất biến quy mô `< 1e-12` trên panel tổng hợp có thời gian và doanh nghiệp chưa từng thấy (`test_ratios.py`); do bộ dữ liệu ngoài **`american_bankruptcy.csv` chưa có sẵn trong workspace**, chưa thực hiện train lại trên dữ liệu Mỹ thô thực tế.

---

## 2. Đối chiếu Đóng Lỗi P1 (11/11 Hạng mục)

| ID | Trạng thái | Biện pháp đã triển khai & Bằng chứng kiểm chứng |
|---|---|---|
| **FIN-001** | **ĐÃ ĐÓNG** | Chuẩn hóa parser số liệu tiếng Việt chặt trong `frontend/src/lib/number-input.ts` (`parseStrictViNumber`), áp dụng cho `statement-import.ts` và `bankruptcy-input.ts`, từ chối dạng mơ hồ (`"0.500"`). Kiểm chứng bằng `frontend/tests/*.test.mjs` (`18/18` pass) và `analyst-workflow.spec.ts`. |
| **FIN-002** | **ĐÃ ĐÓNG** | Loại ngân hàng, chứng khoán, bảo hiểm khỏi tính toán `reported_ratios`, nhóm quy mô (`_size_groups`), lọc sàng lọc và trung bình/trung vị peer trong `load_universe.py`, `portfolio/service.py`, `companies/service.py`. Kiểm chứng trong `real_data_e2e.py` (xác nhận `"VCB"` bị loại khỏi peer phi tài chính) và `backend/tests/modules/test_companies.py`. |
| **MR-001** | **ĐÃ ĐÓNG** | Đồng bộ lại `release/runtime/scoring_dataset.csv` với `artifacts/20261128T130545288046Z/model_dataset.csv` theo khóa `(ticker, year)` và cập nhật `release/runtime/checksums.sha256` (`T-021`); `install_release.py` lưu đầy đủ `baseline_delta_AP`, `baseline_delta_F2`, `limitations` vào `ModelVersion.metrics`. `test_install_release.py` đối chiếu khớp `100%` ma trận nhầm lẫn trong `run_summary.json` (`n=1261, positives=203, [TN=965, FP=93, FN=19, TP=184]`) và được `real_data_e2e.py` xác nhận qua API. |
| **MR-STR-01** | **ĐÃ GIẢM THIỂU Ở PRODUCTION + NGHIÊN CỨU `v3`** | Production hiện tại công bố minh bạch `baseline_delta_F2`, `baseline_delta_AP`, `limitations` trên `ModelVersion.metrics` và lưu `Score.current_interest_shortfall` (`load_universe.py`, `workers/scoring.py`) để gắn nhãn/cảnh báo phân biệt ca không thiếu hụt lãi vay hiện tại. Song song, `research/distress_v3` tách mục tiêu `onset` vs `continuation`; kết quả thực nghiệm (Mục 4) giữ `research_only_below_gate`. |
| **MR-STR-02** | **ĐÃ GIẢI QUYẾT Ở `distress_v3` (CHƯA THAY ARTIFACT VN v1)** | `research/distress_v3/features.py` sử dụng trực tiếp `ebit_vas = pretax_income + normalized_interest` thay vì `is_ebit` vendor (kiểm chứng tách biệt trên `VIC`/`MSN` trong `test_distress_v3.py`). Mô hình production VN v1 chưa bị thay thế vì `distress_v3` chưa đạt cổng `CI95` vượt baseline. |
| **MR-STR-03** | **ĐÃ GIẢI QUYẾT KIẾN TRÚC + SẴN SÀNG `ratio_v2`** | Tách hẳn hai workbench (`Kiệt quệ tài chính (VN)` vs `Dự báo phá sản (US)`), khóa cứng `market="US"` (`bankruptcy/schemas.py`, `bankruptcy.tsx`), xóa lựa chọn `Việt Nam · thử nghiệm`, thêm Altman Z (1968) và kiểm định đối chiếu `unseen_companies`. Pipeline `research/bankruptcy/ratios.py` + `train_ratios.py` sẵn sàng cho nâng cấp `us_bankruptcy_ratio_v2` khi nạp `american_bankruptcy.csv`. |
| **ARCH-001** | **ĐÃ ĐÓNG** | Rollback không chu kỳ theo `rolled_back_at` & lịch sử chuyển trạng thái theo từng `model_family` trong `admin/service.py` và ràng buộc Alembic `0008` (`ux_model_versions_single_production`), cho phép re-promote bản cũ và tránh ping-pong `v3 ↔ v2`. Kiểm chứng qua `test_admin.py` và UI `admin.tsx`. |
| **ARCH-002** | **ĐÃ ĐÓNG** | `weekly-batch-scoring` đặt `overwrite=False` (`workers/celery_app.py`), `workers/scoring.py` bỏ qua bản ghi không đổi để giữ nguyên `scored_at`, ghi lịch sử thay đổi vào `score_revisions`, tách riêng `run_purpose="shadow"` không bắn alert/xóa cache, và chống trùng lặp alert bằng `trigger_fingerprint` (`alerts/evaluator.py`). Kiểm chứng qua `real_data_e2e.py` (kể cả replay & staging batch) và `test_alerts.py`. |
| **ARCH-003** | **ĐÃ ĐÓNG** | Mọi 8 bề mặt giám sát/báo cáo VN đều lọc chặt `Score.model_version == active_model_version` và `Score.run_purpose == "production"`, không fallback sang bản đã rollback hoặc staging/shadow; rollback/promote vô hiệu hóa Redis cache generation; `us_bankruptcy` độc lập hoàn toàn với `vn_distress`. Kiểm chứng trong `real_data_e2e.py` (`T-012`, `T-024`). |
| **DEF-03** | **ĐÃ ĐÓNG** | Bổ sung thao tác vô hiệu hóa và kích hoạt lại tài khoản trên `frontend/src/pages/admin.tsx` gắn với `DELETE /api/v1/admin/users/{id}`. Kiểm chứng trình duyệt thật qua `frontend/e2e/admin-users.spec.ts`. |
| **SEC-001** | **ĐÃ ĐÓNG** | `Settings.env` nhận cả `ENV` và `APP_ENV` (`AliasChoices`), `Settings(env="production", ...)` fail-closed khi thiếu cấu hình bảo mật production. Kiểm chứng trong `test_database_config.py`, `test_security_guards.py`, và `real_data_e2e.py`. |

---

## 3. Đối chiếu Đóng Lỗi P2 (14/14) và P3 / UX / QA

### 3.1 Lỗi P2

- **`RD-002` (Đóng):** Company & Bankruptcy PDF (`reporting/pdf.py`, `reporting/service.py`) hiển thị `model_version`, `threshold`, `artifact_sha256`, `calibrated`, `target_definition`, `current_interest_shortfall`, timestamp song song `UTC+7` & `UTC`, và disclaimer; sửa test đảo ngược trong `test_reporting.py` và kiểm chứng trong `real_data_e2e.py`.
- **`RD-003` (Đóng):** Chuẩn hóa `fiscal_exchange()` cho `_size_groups()` (`portfolio/service.py`) và các màn hình VN (`T-015`).
- **`FIN-003` (Đóng):** Bổ sung `peer_median` / `industry_median` thay trung bình nhạy ngoại lai trên peer/ngành (`companies/service.py`), kiểm chứng qua `test_companies.py` & `real_data_e2e.py`.
- **`MR-002` (Đóng):** Lọc bỏ các cột nội bộ `missingindicator_*` không hoạt động khỏi giải thích SHAP trên Web và PDF (`inference/explanations.py`, `reporting/pdf.py`, `format.ts`); kiểm chứng bởi `test_service.py`, `analyst-workflow.spec.ts`, và `real_data_e2e.py`.
- **`MR-003` & `ARCH-004` (Đóng):** `BankruptcyRequest` kiểm tra `report_year` động theo năm hiện hành (`1999..date.today().year`), `nonnegative` cho nhóm biến tài sản/nợ/doanh thu/vốn hóa, `X10 > 0`, `X1 <= X10`, `X14 <= X17`, `X5 <= X1` ở cả backend (`bankruptcy/schemas.py`) và frontend (`bankruptcy-input.ts`); kiểm chứng qua `test_bankruptcy.py`, `bankruptcy-input.test.mjs`, `bankruptcy-workbench.spec.ts`.
- **`MR-004` (Đóng):** API `BankruptcyInfo` và trang `bankruptcy.tsx` + PDF công bố song song chỉ số `Toàn bộ tập test` và `DN chưa từng thấy (unseen_companies)` kèm `seen_company_overlap_ratio` (`T-019`, `T-020`).
- **`DEF-06`, `DEF-07`, `DEF-11` (Đóng):** `AlertService.acknowledge()` đặt `is_read=True`; giữ khả năng `can_assign` kể cả khi AlertRule gốc bị xóa; `ScoreComparison` kiểm tra đổi cơ sở phiên bản (`basis_changed` / `sameScoreBasis`) trước khi tính delta (`watchlist/service.py`, `risk.test.mjs`).
- **`SEC-002`, `SEC-003`, `SEC-004`, `SEC-005` (Đóng):** Giới hạn batch `<= 200` (cả VN `/inference/predict/batch` và US `/bankruptcy/predict/batch`), ràng buộc mật khẩu tối thiểu khi admin tạo user, bắt buộc `artifact_sha256 NOT NULL` ở Alembic `0008` và kiểm tra checksum trước `joblib.load()`, rate limit Redis, bảng danh bạ `GET /api/v1/users/assignable`, và ghi audit đầy đủ trên các route quản trị/thao tác/từ chối truy cập. Kiểm chứng xuyên suốt trong `backend/tests` (`309` tests).

### 3.2 P3, Nghiệp vụ & Chất lượng Bộ Test (`QA-001`..`QA-008`)

- **Nghiệp vụ & UX:** Đã đồng nhất thang điểm `0–1` (3 chữ số thập phân, bỏ `%` cho điểm ML chưa hiệu chuẩn), đồng nhất 3 mức rủi ro (`Thấp / Trung bình / Cao`), bắt chuyển bậc `medium → high` cho rule cảnh báo, thêm cờ cảnh báo Nghị định 155/2020 Điều 120 (`analytics/regulatory.py`), chuẩn hóa `GET /watchlists/{id}` chỉ đọc (chỉ cập nhật `last_viewed_at` qua `POST /ack-view`), truyền `?year=` khi điều hướng tới Hồ sơ DN, bảo quản bản nháp biểu mẫu qua hết hạn JWT, và escape công thức CSV/Excel (`excel.py`, `financial-workflows.test.mjs`).
- **QA & Anti-Fake (`QA-001`..`QA-008`):** Loại bỏ nhánh silent skip trong `research/bankruptcy/tests/test_runtime.py`, bỏ đường dẫn `/workspace/` cứng trong test Python mới, chạy toàn bộ bộ kiểm thử trên **SQL Server 2022 + Redis + Celery + Playwright thật** không `sqlite://`, không `MagicMock` Redis/Auth, và khóa cổng `skipped == 0` ở cả JUnit XML, `unittest`, `npm test`, và Playwright JSON.

---

## 4. Kết quả Thực nghiệm Nghiên cứu Mới (`distress_v3` & `us_bankruptcy_ratio_v2`)

### 4.1 `research/distress_v3` trên Dữ liệu Parquet HOSE/HNX Thật

Nguồn bằng chứng: [`artifacts/distress-v3-20261203T223253Z/report.md`](../../../artifacts/distress-v3-20261203T223253Z/report.md), [`metrics.json`](../../../artifacts/distress-v3-20261203T223253Z/metrics.json), [`metadata.json`](../../../artifacts/distress-v3-20261203T223253Z/metadata.json) (`26` features: 13 tỷ số chuẩn Thông tư 200 + 13 `lag1`; chia thời gian có embargo: `train <= 2020`, `embargo = 2021`, `val = 2022`, `embargo = 2023`, `test = 2024-2025`):

| Bài toán (Stage) | Tập Test (`n` / `positives`) | Mô hình thắng CV | Test AP (ML Uncal / Cal) | Baseline tốt nhất (`interest_ebit_vas_gap_to_assets` AP) | Bootstrap ΔAP 95% CI (2.000 mẫu) | Trạng thái cổng |
|---|---|---|---|---|---|---|
| **`onset`** (`Healthy_t → Distressed_{t+1}`) | `n = 1.157`, `pos = 51` (`4,41%`) | `logistic_regression` | `0.1615` / `0.1615` (`ROC_AUC = 0.8272`, `F2 = 0.3277`, `Brier Cal = 0.0429`, `ECE Cal = 0.0390`) | `0.1395` (`ROC_AUC = 0.8143`, `F2 = 0.3221`) | `+0.0220` `[-0.0526, +0.0943]` | **`research_only_below_gate`** |
| **`continuation`** (`Distressed_t → Distressed_{t+1}`) | `n = 110`, `pos = 34` (`30,91%`) | `random_forest` | `0.4346` / `0.2613` (`Brier Cal = 0.2250`, `ECE Cal = 0.0983`) | `0.3788` (`ROC_AUC = 0.5681`, `F2 = 0.6735`) | `-0.1174` `[-0.2689, -0.0239]` | **`research_only_below_gate`** |

> **Nhận xét Model Risk:** Trên tập `onset`, hồi quy logistic dùng bộ đặc trưng Thông tư 200 cải thiện điểm ước lượng (`AP +0.0220`), nhưng khoảng tin cậy 95% bootstrap theo cụm doanh nghiệp vẫn cắt qua `0`. Trên tập `continuation`, tập validation (`n = 24, pos = 5`) quá nhỏ khiến isotonic calibration làm tụt `Test AP` từ `0.4346` xuống `0.2613`. Vì vậy, việc giữ nguyên nhãn `research_only_below_gate` và không thay thế production là quyết định đúng quy chuẩn rủi ro mô hình.

### 4.2 `us_bankruptcy_ratio_v2` (`research/bankruptcy/train_ratios.py`)

- Đã xây dựng biến đổi tỷ số chuẩn hóa theo Tổng tài sản (`X10`) và Doanh thu (`X9`) trong [`research/bankruptcy/ratios.py`](../../../research/bankruptcy/ratios.py), kiểm chứng `test_collinear_columns_do_not_change_ratios` và `test_scale_invariance_and_compatible_v2_bundle` (sai khác dự báo giữa `1x`, `25x`, `25_000x` `< 1e-12`).
- **Giới hạn dữ liệu cục bộ:** File `american_bankruptcy.csv` không có trong workspace; để nâng cấp artifact production từ `bankruptcy-20261130T062009Z` lên `us_bankruptcy_ratio_v2`, cần cung cấp `american_bankruptcy.csv` và chạy `python -m research.bankruptcy.train_ratios --input <path>`.

---

## 5. Bảng Bằng chứng Kiểm chứng Cuối cùng (Chạy tươi sau sửa đổi cuối)

| Hạng mục | Lệnh chạy | Kết quả quan sát trực tiếp | Tệp chứng từ |
|---|---|---|---|
| **Research Distress v3 & US Ratio v2** | `docker run --rm -e "PYTHONPATH=/workspace/backend:/workspace" -v "${PWD}:/workspace" -w /workspace riskdesk-backend-test:1.0.0 pytest /workspace/research/distress_v3/tests /workspace/research/bankruptcy/tests/test_ratios.py -v` | `6 passed, 1 warning in 19.59s` (`0 failed, 0 skipped`, exit `0`) | `artifacts/distress-v3-20261203T223253Z/manifest.sha256` |
| **Frontend Unit & Build** | `cd frontend && npm test && npm run build` | `18 passed, 0 failed, 0 skipped`; `tsc --noEmit && vite build` exit `0` | — |
| **Real-Data E2E + Bankruptcy Unittest + Backend Regressions + Playwright E2E** | `powershell -ExecutionPolicy Bypass -File backend/tests/run-real-data-e2e.ps1 -BackendRegression -BrowserE2E -SkipBuild` | Exit `0`: `real_data_e2e.py` `76` OpenAPI ops; `research/bankruptcy/tests` `Ran 12 tests in 9.662s, OK`; `backend/tests` `309 passed, 0 failed, 0 errors, 0 skipped` (`312.47s`); Playwright `4 passed, 0 failed, 0 skipped, 0 flaky` (`15.3s`) | [`artifacts/phase5/backend-regressions.xml`](../../../artifacts/phase5/backend-regressions.xml), [`artifacts/phase5/playwright-report.json`](../../../artifacts/phase5/playwright-report.json) |
| **GATE-03 Anti-Fake Scan** | Quét `git diff` nhóm test & 4 file test mới (`test_install_release.py`, `test_distress_v3.py`, `test_ratios.py`, `bankruptcy-workbench.spec.ts`) | `0` vi phạm mẫu cấm (`new_file_hits=0`; `diff_hits=3` chỉ là cấu hình mount `/workspace/` trong `docker-compose.real-data.yml` & `run-real-data-e2e.ps1`) | — |
