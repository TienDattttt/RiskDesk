# 07 — Hệ thống Cổng Kiểm chứng Chống Pass Ảo, Chống Mock & Chống Test Ảo (`GATE-01`..`GATE-10`)

> **Luật sắt:** *"Không có bằng chứng chạy tươi với exit code 0 và 0 skipped trong chính vòng hiện tại ⇒ CHƯA ĐẠT."* Mọi khẳng định bằng lời (`"nên pass"`, `"đã sửa xong"`, `"test ổn"`) bị Orchestrator từ chối ngay lập tức.

---

## 1. Mười Cổng Kiểm duyệt Bắt buộc (`GATE-01`..`GATE-10`)

| Cổng | Tên cổng | Tiêu chí PASS (Máy kiểm tra được) | Điều kiện FAIL lập tức |
|---|---|---|---|
| **`GATE-01`** | **Scope Lock (Chống lan man)** | `git diff --name-only` là tập con chính xác của `allowed_files` trong `TASK_DISPATCH_BRIEF`. | Bất kỳ file nào bị sửa/tạo ngoài `allowed_files` mà chưa có `SCOPE_CHANGE_REQUEST` được duyệt. |
| **`GATE-02`** | **True TDD Red-Green (Chống test ảo)** | Có bằng chứng test mới **FAIL** trên code trước khi sửa với thông báo lỗi đúng logic nghiệp vụ (không phải `ImportError`/`SyntaxError`), sau đó **PASS** trên code sau khi sửa. Với bugfix: chứng minh khi revert phần sửa thì test FAIL trở lại. | Test pass ngay cả trước khi sửa bug (test không đo hành vi mới / assertion rỗng). |
| **`GATE-03`** | **Zero Banned Mocks & Shims (Chống mock gian lận)** | Không có mẫu cấm trong các test tích hợp/bảo mật/DB/cache/worker mới hoặc sửa đổi (xem Mục 2 bên dưới). | Dùng `sqlite://` giả SQL Server, `dict` `Mock` giả Redis, `memory://` giả Celery, hoặc `dependency_overrides[get_current_user]` / `[get_db_session]` trong test kiểm tra auth/audit/RBAC. |
| **`GATE-04`** | **Zero Skips & Zero Silent Partial Skips (Chống pass ảo)** | JUnit XML của pytest có `skipped="0"` và `errors="0"` và `failures="0"`; output `unittest` không chứa `skipped=`; output `npm test` & Playwright có `0 skipped`; không có nhánh `if path.exists():` bỏ qua assertion mà không `fail`. | Bất kỳ test nào bị `skip`, `xfail` không có lý do phê duyệt, hoặc nhánh `if` nuốt mất kiểm thử trên Windows/Linux. |
| **`GATE-05`** | **Real-Stack Integration Parity** | Các task chạm DB/Redis/Celery/HTTP/UI phải chạy pass trên **SQL Server 2022 + Redis + Celery + Artifact thật** (không chạy riêng lẻ với fixture 2-feature giả cho các luồng yêu cầu artifact thật). | Chỉ chạy test đơn vị tách rời mà không kiểm tra tích hợp thật khi task đụng DB/cache/worker/API. |
| **`GATE-06`** | **Anti-Tautology & Oracle Independence** | Assertion đối chiếu với **giá trị tính tay độc lập (golden expected values)**, bản ghi DB/PDF/Excel giải mã thật (`pypdf`/`openpyxl`), hoặc kiểm tra tính chất toán học bất biến (`predict(k*X)==predict(X)`, `base + sum(SHAP) ≈ output`). | Test gọi lại chính hàm vừa viết hoặc copy y nguyên công thức bug để so với nhau; test chỉ check `status_code == 200` mà không kiểm tra payload/DB/file tải ra. |
| **`GATE-07`** | **Artifact, Hash & Data Lineage Integrity** | Mọi artifact `.joblib`/`.pkl`/`.csv` đều khớp SHA-256 trong `checksums.sha256` / `manifest.json`; metric lưu trong `run_summary.json` khớp 100% khi chấm lại trên `scoring_dataset.csv` bằng đúng artifact đó. | Lệch dù chỉ 1 dòng (như lỗi `CVT 2024` `TP=184` vs `185`), hoặc thiếu checksum. |
| **`GATE-08`** | **OpenAPI & TypeScript Contract Sync** | Khi sửa bất kỳ schema/router FastAPI nào: chạy `npm run generate:api` tạo 0 diff bất ngờ; `cd frontend && npm run build` exit 0 với 0 lỗi TypeScript; không dùng `any` hay định nghĩa tay trùng lặp thay cho `Schema<...>`. | Frontend tự bịa interface tách rời OpenAPI, hoặc build báo lỗi TS. |
| **`GATE-09`** | **Security & No-Secret-Leakage Check** | Không đọc/commit `.env` thật; không rò rỉ password/JWT/raw features/Pydantic traceback vào response hoặc `audit_logs`; kiểm tra đủ 401/403/404/422/429 trên các route bị chạm. | Lộ stacktrace, thiếu check quyền, hoặc commit thông tin nhạy cảm. |
| **`GATE-10`** | **Fresh Re-Verification by Orchestrator** | Orchestrator tự chạy lại lệnh kiểm chứng trên working tree cuối cùng (sau mọi chỉnh sửa của vòng debate) và lưu nguyên văn lệnh + exit code + số lượng pass/fail/skip. | Dựa vào kết quả chạy từ trước lần chỉnh sửa cuối cùng ("đã pass ở vòng 1 rồi"). |

---

## 2. Danh sách Mẫu Cấm & Bộ Quét Tự động (Chạy ở mọi Vòng Review)

### 2.1 Các mẫu bị CẤM tuyệt đối trong Test Tích hợp / Bảo mật / Nghiệp vụ

| Hạng mục | Mẫu CẤM (Reject ngay) | Thay thế BẮT BUỘC |
|---|---|---|
| **Database** | `create_engine("sqlite://")`, `@compiles(..., "sqlite")`, monkeypatch `acquire_transaction_lock = lambda *a: True` | SQL Server 2022 thật (`MSSQL_TEST_DATABASE_URL` hoặc Testcontainers SQL Server 2022) chạy đủ Alembic `0001..head`. |
| **Redis / Cache / Rate Limit** | `redis.get = Mock(side_effect=dict.get)`, bỏ qua test khi `REDIS_TEST_URL` trống | Container Redis thật (`REDIS_TEST_URL`), test cả TTL, key UTF-8, và cache invalidation giữa các request. |
| **Celery Worker** | Fallback `memory://` / `cache+memory://` hoặc `task.apply()` để giả worker cho test concurrence/retry/lock | Celery worker thật kết nối Redis thật và SQL Server thật (chỉ chấp nhận gọi trực tiếp pure helper cho test toán học đơn vị, không thay thế test worker). |
| **Auth / RBAC / Audit HTTP** | `app.dependency_overrides[get_current_user] = ...`, `app.dependency_overrides[get_db_session] = lambda: None` trong test endpoint bảo mật/audit | Đăng nhập thật qua `POST /api/v1/auth/login` lấy Bearer JWT thật, kiểm tra dòng sinh ra trong bảng `audit_logs` trên SQL Server thật. |
| **Silent / Hardcoded Path Skips** | `Path('/workspace/...')`, `if (root / 'manifest.json').exists():` không có `else: fail`, `pytest.skip(...)` trong bộ kiểm thử gate | `Path(__file__).resolve().parents[...]` + `assert path.is_file()` + chạy pytest kèm `--junitxml` kiểm tra `skipped == 0`. |
| **Fake UI Verification** | Chỉ test hàm util rồi tuyên bố "đã kiểm tra giao diện / luồng bấm nút" | Test Playwright thật (`frontend/e2e/*.spec.ts`) chạy trình duyệt kết nối tới backend + DB thật, **không dùng `page.route()` mock API backend**. |
| **Fake ML Verification** | Dùng `DummyClassifier` hoặc random split thay temporal split; refit trên test rồi báo metric cũ; chỉ báo ROC-AUC mà giấu AP/Precision/Recall/F2/Unseen/Baseline delta | Đánh giá temporal out-of-time trên đúng estimator đã khóa, báo đủ AP, ROC-AUC, Precision, Recall, F1, F2, Brier, Confusion Matrix, `unseen_companies` và so sánh với baseline kế toán + bootstrap CI95. |

### 2.2 Lệnh Quét Nhanh Chống Mẫu Cấm (Orchestrator chạy trên `git diff`)

```powershell
# 1. Kiểm tra file thay đổi nằm trong allowed_files
git diff --name-only

# 2. Quét mẫu cấm trong các file test mới/sửa (kiểm tra thủ công kết quả trả về)
git diff -- 'backend/tests/**' 'research/**/tests/**' 'frontend/tests/**' 'frontend/e2e/**' |
  Select-String -Pattern '^\+.*(sqlite://|/workspace/|skipTest|pytest\.skip|MagicMock|dependency_overrides|page\.route\(|memory://|TODO|FIXME)'
```
> *Lưu ý:* Nếu một test đơn vị thuần túy (ví dụ test lỗi ngoại lệ ổ đĩa hoặc clock boundary) buộc phải dùng monkeypatch cực hẹp cho đồng hồ/I/O, Coder phải ghi lý do kỹ thuật trong `CODER_EVIDENCE_PACKET` và được cả Reviewer lẫn Orchestrator phê duyệt tường minh; **không bao giờ** chấp nhận ngoại lệ cho DB, Redis, Auth, Audit, hoặc Path artifact.

---

## 3. Ma trận Lệnh Kiểm chứng Thật Theo Loại Thay đổi

Mọi lệnh dưới đây phải chạy từ thư mục gốc `d:\KiCuoiCung\DATN\financial_distress` (trừ khi ghi rõ `cd frontend`), bắt buộc **exit code 0** và **0 skipped**:

| Loại thay đổi | Bộ lệnh bắt buộc phải chạy tươi | Bằng chứng phải đính kèm |
|---|---|---|
| **Backend unit + security + pure finance** | `$env:PYTHONPATH="backend"; .\backend\.venv\Scripts\python.exe -m pytest backend/tests/test_database_config.py backend/tests/test_migrations.py backend/tests/test_security_guards.py backend/tests/modules/inference/test_statements.py -v --junitxml=artifacts/gate-unit.xml` | Số `passed`, `failures="0"`, `errors="0"`, `skipped="0"` trong XML. |
| **Research / Bankruptcy / Distress v3** | `$env:PYTHONPATH="backend"; .\backend\.venv\Scripts\python.exe -m unittest discover -s research/bankruptcy/tests -v` và (từ Phase 5) `pytest research/distress_v3/tests research/bankruptcy/tests/test_ratios.py -v` | Toàn bộ test `ok`, **không có dòng `skipped`**. |
| **Backend SQL Server + Redis + Celery Regression (Full)** | `pwsh -File backend/tests/run-real-data-e2e.ps1 -BackendRegression` | Exit code `0`, JUnit XML xác nhận **0 skipped**, toàn bộ 66+ OpenAPI operations + real-data assertions pass. |
| **Frontend Unit + TypeScript Build** | `Set-Location frontend; npm test; npm run build` | `fail 0`, `skipped 0`, `vite build` exit `0` với `0` lỗi TypeScript. |
| **OpenAPI Sync Check** | Chạy API thật cổng 8000 → `Set-Location frontend; npm run generate:api; git diff --exit-code src/lib/generated-api.ts` | Exit code `0` (không có drift giữa backend OpenAPI và `generated-api.ts`). |
| **Frontend Browser E2E (Playwright thật)** | `Set-Location frontend; $env:PLAYWRIGHT_BASE_URL="http://127.0.0.1:8080"; npm run test:e2e` | Toàn bộ spec pass trên trình duyệt thật chống vào stack Docker thật, 0 console errors, 0 HTTP 5xx, 0 skipped. |

---

## 4. Checklist Nghiệm thu Toàn bộ Refactor (Final Release Sign-Off)

Chỉ khi **100% các mục dưới đây có bằng chứng tươi** sau `T-024`, Orchestrator mới được tuyên bố hoàn thành refactor:

- [ ] **11/11 lỗi P1** trong [`01-AUDIT-VERIFICATION.md`](./01-AUDIT-VERIFICATION.md) đã có regression test RED→GREEN trên stack thật và vượt qua `GATE-01`..`GATE-10`.
- [ ] **14/14 lỗi P2** (gồm `RD-002`, `RD-003`, `FIN-003`, `MR-002..004`, `ARCH-004`, `DEF-06/07/11`, `SEC-002..005`) đã sửa dứt điểm, test đảo ngược `test_reporting.py:81` đã được sửa đúng chiều provenance.
- [ ] **Kiến trúc Production Dual-Workbench (`ADR-001`):**
  - **Workbench 1 (VN):** Core HOSE/HNX sạch (EWS kiệt quệ + Altman Z″ + Nghị định 155/2020), không còn ngân hàng trong peer phi tài chính, không còn `%` cho điểm chưa hiệu chuẩn, không còn `missingindicator_*` thô.
  - **Workbench 2 (US Bankruptcy — BẬT Ở PRODUCTION):** Hoạt động đầy đủ cho end-user trong mục riêng `Dự báo phá sản (US)` (nhập tay chặt `nonnegative` + accounting bounds + CSV batch ≤ 200 + Altman Z 1968 + lịch sử `bankruptcy_assessments` + xuất PDF + quản trị trong `model_versions(model_family='us_bankruptcy')`), xóa bẫy `Việt Nam · thử nghiệm`, công bố song song `unseen_companies`, và sẵn sàng nâng cấp mô hình bất biến quy mô `us_bankruptcy_ratio_v2`.
- [ ] **Quản trị mô hình & Vận hành (`ADR-002`..`ADR-004`):** Rollback 3 phiên bản `v3 → v2 → v1` hoạt động sạch độc lập theo từng `model_family`; 100% màn hình VN bám đúng active production `vn_distress`; staging batch chạy chế độ `shadow` không bắn alert; chạy lại batch không sinh alert trùng và không phá `scored_at`; `/ready` tách biệt hai họ mô hình.
- [ ] **Bảo mật (`ADR-006`):** `APP_ENV=production` fail-closed hoàn toàn; SHA-256 bắt buộc không TOCTOU trước mọi `joblib.load()`; rate limit Redis + giới hạn batch 200 + Nginx security headers + nút Vô hiệu hóa/Kích hoạt lại user hoạt động trên UI thật.
- [ ] **Zero-Skip & Zero-Fake Proof:** Toàn bộ `run-real-data-e2e.ps1 -BackendRegression`, `npm test`, `npm run build`, Playwright E2E, `research/bankruptcy/tests` và `research/distress_v3/tests` chạy xanh hoàn toàn với **0 failed, 0 skipped**.
