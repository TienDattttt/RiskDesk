# Financial Distress Notebook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Giao một notebook đã chạy trên dữ liệu thật, hiển thị đủ kết quả và có thể chuyển cho Claude Code review.

**Architecture:** Tất cả hàm xử lý, kiểm thử logic và training nằm trong notebook. Cache nguồn, artifacts và tài liệu là file phụ trợ; không có module training ngoài notebook. Thực thi trực tiếp trong phiên hiện tại theo yêu cầu triển khai đã được duyệt.

**Tech Stack:** Python 3.11, pandas, pyarrow, numpy, scikit-learn, matplotlib, nbformat/nbclient, joblib.

**Spec:** `docs/superpowers/specs/2026-11-28-financial-distress-notebook-design.md` (người dùng duyệt 2026-11-28).

## Global Constraints

- Một notebook; backup bản gốc nguyên byte; không giữ output huấn luyện cũ.
- HF revision `a86d37d960c74890d39299d3e400802f832cc789`; xác minh SHA-256 đủ 6 Parquet.
- Nhãn hai năm EBIT < lãi vay; dùng `is_ebit` trực tiếp theo cập nhật dữ liệu ở spec, expense = -signed expense khi giá trị gốc <=0; dấu bất thường unknown.
- Unknown label không được đổi thành 0; ghép đúng năm lịch, không ghép hàng liền nhau khi năm bị hổng.
- Train target <=2019; validation 2021–2022; test 2024–2025; embargo 2020/2023.
- Pipeline fit trong CV; model selection bằng train CV AP, threshold bằng validation F2; không chọn lại từ test.
- Baseline DummyClassifier và bad_t, cùng quan sát test; lưu predictions, metrics, manifest và artifact.
- Chỉ báo kết quả chạy thật; thất bại phải hiện rõ. Thiếu ngày công bố: hồi cứu theo năm, không khẳng định point-in-time.

## Review Focus

- Báo cáo thiếu năm hoặc lãi vay âm không được tạo nhãn healthy giả (Task 2 tests).
- Trùng mã công ty/năm trên hai sàn không được âm thầm hợp nhất (Task 2 tests).
- Mẫu số không dương và cả cột missing không được tạo inf hoặc làm đổi feature schema (Task 2 tests).
- Các hàng cùng năm phải nằm cùng CV fold, và label train phải trước feature validation (Task 2 tests).
- Artifact reload phải giữ preprocessing, feature order, class-1 score và threshold (Task 4 verification).

## Tasks

### Task 1: Bảo toàn dữ liệu gốc và môi trường

**Files:** backup notebook; `.venv/`; `requirements-lock.txt`; `docs/superpowers/plans/2026-11-28-financial-distress-progress.md`.
**Interfaces:** output môi trường Python và nguồn cache có checksum; không phụ thuộc module ngoài notebook.

- [x] Sao chép notebook gốc, đối chiếu SHA-256.
- [x] Cài môi trường riêng; ghi phiên bản thật.
- [x] Đọc dictionary/schema và kiểm tra số liệu, xác định mapping tường minh và cờ loại schema tài chính.
- [x] Xác minh metadata GitHub/Zenodo, chỉ tải metadata/chỉ mục, không tải archives PDF.

### Task 2: Hàm dữ liệu và kiểm thử notebook

**Files:** `e2e_fin_distress.ipynb`, cell functions và cell logic tests.
**Interfaces:** `validate_long(df)`, `safe_ratio(numerator, denominator)`, `make_supervised(panel, feature_names)`, `make_year_folds(train, validation_years)`, `build_pipeline(estimator, scale)`, `choose_threshold(y, scores)`, `evaluate_scores(y, scores, threshold)`.

- [x] Viết và chạy ca kiểm thử trước implementation: nhãn đúng hai năm, gap không nối, missing/negative interest unknown, chi phí 0, biên PBT=0, duplicate keys/cross-exchange, safe division, temporal folds và pipeline fit.
- [x] Quan sát thất bại do thiếu hàm; triển khai hàm tối thiểu và chạy lại toàn bộ logic tests.
- [x] Tải/pivot đúng item codes, audit coverage/công thức; lập mẫu và báo attrition trong notebook.

### Task 3: Chọn mô hình và đánh giá có kiểm soát

**Files:** notebook cells train EDA, CV, validation threshold, test, plots.
**Interfaces:** dùng functions Task 2; X chỉ explicit feature list; CV index tương ứng train reset_index.

- [x] Khóa config/feature list/eligibility trước khi nhìn test metrics.
- [x] Hiển thị train missingness, class counts, distributions; CV summary/fold results cho dummy, logistic, tree, forest, histogram boosting với search nhỏ định trước.
- [x] Chọn winner bằng CV AP, fit train; chọn validation F2 threshold, lưu selection lock.
- [x] Test winner (0.5 và threshold đã khóa), dummy và bad_t; hiển thị metrics, confusion matrices, PR/ROC, kết quả từng năm và giải thích mô hình trên validation.

### Task 4: Thực thi, tái lập và giao review

**Files:** notebook executed outputs; `artifacts/`; `requirements-lock.txt`; tài liệu review.
**Interfaces:** model bundle gồm pipeline + feature_names + threshold + target/source/split metadata.

- [x] Validate/compile notebook; chạy kernel sạch bằng nbclient và lưu mọi output.
- [x] Kiểm metrics lại từ predictions đã lưu, artifact reload predictions khớp, checksums không đổi.
- [x] Review độc lập toàn notebook về nhãn, thời gian/leakage, mapping, outputs thật; sửa lỗi quan trọng và kiểm thử.
- [x] Đóng gói notebook và artifacts/tài liệu cần thiết để chuyển review, không đóng gói venv/cache PDF lớn.

Không có Git repository nên không tạo commit/worktree hay dùng các script đòi Git. Ghi tiến độ vào ledger và giữ lại để phục vụ review.
