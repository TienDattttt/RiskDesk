# RiskDesk — Bộ tài liệu Refactor theo chuẩn Spec-Driven & Multi-Agent Loop

> **Baseline đóng băng (Frozen Repo Snapshot)**
> - **Repository:** `d:\KiCuoiCung\DATN\financial_distress`
> - **Branch:** `codex/bankruptcy-prediction`
> - **HEAD đã kiểm chứng:** `1e750e5e3177f55878323717dc1457109f17ca72`
> - **Báo cáo audit nguồn được phản biện:** `docs/audit/reports/2026-12-03-riskdesk-initial.md`
> - **Ngày chốt tài liệu:** `2026-12-03`
> - **Trạng thái mã nguồn:** Tài liệu này KHÔNG thay đổi application code, DB, model artifact hay git history. Đây là nguồn chân lý duy nhất (Single Source of Truth) để Orchestrator, Coding Agent và Reviewer Agent thực thi refactor.

---

## 1. Mục đích & Luật sắt chống lệch quỹ đạo

Bộ tài liệu này giải quyết đồng thời 3 mục tiêu gốc:
1. **Kiểm chứng độc lập toàn diện** báo cáo audit `docs/audit/reports/2026-12-03-riskdesk-initial.md` từ 6 góc nhìn công ty phần mềm: End-User/Product UX, Tài chính–Kế toán (VAS/Altman/Nghị định 155), Model Risk & ML Research, System Architecture & Data Engineering, Security & Compliance, và QA/Test Integrity.
2. **Chốt kiến trúc Production Dual-Workbench cho 2 bài toán đang bị trộn lẫn** (**Workbench 1:** `Financial Distress EWS + Altman Z″ + Nghị định 155/2020` cho DN phi tài chính HOSE/HNX; **Workbench 2:** `US Corporate Bankruptcy Prediction` vận hành chính thức trên Production cho end-user với mô hình tỷ số bất biến quy mô, Altman Z 1968, CSV batch, lưu lịch sử, xuất PDF và quản trị trong cùng `model_versions` phân tách theo `model_family`) dựa trên nghiên cứu học thuật và chuẩn công nghiệp (IFRS 9 / Basel / SR 11-7 / Moody's RiskCalc / Bloomberg DRSK).
3. **Thiết lập quy trình thực thi Spec → Plan → Task → Orchestrator/Coder/Reviewer Debate Loop** có cổng kiểm chứng tự động chống **pass ảo, mock lạm dụng, test ảo, bỏ qua ngầm (silent skip), lan man (scope drift) và ảo giác (hallucination)**.

---

## 2. Bản đồ tài liệu & Thứ tự đọc bắt buộc

| Thứ tự | Tệp | Vai trò | Ai bắt buộc phải đọc |
|---|---|---|---|
| 1 | [`01-AUDIT-VERIFICATION.md`](./01-AUDIT-VERIFICATION.md) | Đối chiếu từng mục trong `2026-12-03-riskdesk-initial.md` + danh mục đầy đủ các lỗi P1/P2/P3, sai lệch nghiệp vụ và lỗ hổng test bị bỏ sót (kèm `file:line` và số đo thực nghiệm). | Human Owner, Orchestrator, Domain Reviewer |
| 2 | [`02-DOMAIN-RESEARCH-AND-ADR.md`](./02-DOMAIN-RESEARCH-AND-ADR.md) | Tổng hợp nghiên cứu học thuật, repo chuẩn, kiến trúc production tương tự, và **8 Architectural Decision Records (`ADR-001`..`ADR-008`)** giải quyết triệt để Financial Distress vs Bankruptcy Prediction và `DEC-001`..`DEC-004`. | Human Owner, Orchestrator, Architect/Finance Reviewer |
| 3 | [`03-SPEC.md`](./03-SPEC.md) | Đặc tả kỹ thuật & nghiệp vụ chuẩn (`INV-01`..`INV-20`), hợp đồng API/DB/ML/UI, ràng buộc toàn cục và Non-Goals. **Không viết code trái tài liệu này.** | Tất cả Agent (Orchestrator, Coder, Reviewer) |
| 4 | [`04-REFACTOR-PLAN.md`](./04-REFACTOR-PLAN.md) | Kế hoạch triển khai theo 6 Phase (`Phase 0` → `Phase 5`), sơ đồ phụ thuộc DAG, file map, migration & chiến lược rollback, và danh mục Review Focus bắt buộc. | Orchestrator, Coder, Reviewer |
| 5 | [`05-TASKS.md`](./05-TASKS.md) | Backlog **24 task nguyên tử (`T-001`..`T-024`)** có khóa đường dẫn tệp (`Files` allowlist), `Consumes/Produces`, test đỏ (RED) viết trước, lệnh verify thật và Definition of Done. | Orchestrator (phân công 1 task/lượt), Coder, Reviewer |
| 6 | [`06-AGENT-ORCHESTRATION-PROTOCOL.md`](./06-AGENT-ORCHESTRATION-PROTOCOL.md) | Quy trình vận hành đội Agent: máy trạng thái `Orchestrator ↔ Coder ↔ Adversarial Reviewer`, định dạng gói bằng chứng, quy tắc tranh biện có bằng chứng, chống drift & giới hạn vòng lặp. | Orchestrator, Coder, Reviewer |
| 7 | [`07-VERIFICATION-AND-ANTI-FAKE-GATES.md`](./07-VERIFICATION-AND-ANTI-FAKE-GATES.md) | Bộ cổng kiểm duyệt chống pass ảo / mock / test ảo (`GATE-01`..`GATE-10`), danh sách mẫu cấm tuyệt đối, ma trận kiểm thử stack thật (SQL Server 2022 + Redis + Celery + Artifact thật + Browser/UI). | Orchestrator, Coder, Reviewer |

---

## 3. Quy tắc sử dụng cho Coding Agent (Bắt buộc)

1. **Đọc đúng phạm vi, không tự chế yêu cầu:** Mỗi lần thực thi 1 task `T-xxx`, Coder chỉ được đọc: `03-SPEC.md` (các mục được trích dẫn), `05-TASKS.md` (duy nhất block của `T-xxx`), `07-VERIFICATION-AND-ANTI-FAKE-GATES.md`, và các file nằm trong mục `Files:` của `T-xxx` cùng caller/callee trực tiếp.
2. **Không bao giờ bỏ qua `RED → GREEN`:** Mọi task sửa bug hoặc đổi contract phải chứng minh test mới **FAIL** trên code cũ trước khi viết code sửa, và **PASS** trên code mới bằng lệnh thật (không mock DB/Redis/auth/artifact).
3. **Không sửa ngoài danh sách file được cấp phép:** Nếu `T-xxx` cần chạm file ngoài `Files:`, Coder phải dừng và gửi `SCOPE_CHANGE_REQUEST` về Orchestrator; cấm tự ý refactor dây chuyền.
4. **Quyền phủ quyết thuộc về bằng chứng chạy thật:** Trong vòng debate giữa Coder và Reviewer, mọi lập luận phải gắn với `file:line`, diff thật, hoặc output nguyên văn kèm exit code. Ý kiến không có bằng chứng bị Orchestrator bác bỏ ngay.
5. **Cổng phê duyệt trước khi code:** Human Owner cần rà soát và xác nhận `ADR-001` đến `ADR-008` trong [`02-DOMAIN-RESEARCH-AND-ADR.md`](./02-DOMAIN-RESEARCH-AND-ADR.md) trước khi cho Orchestrator chạy `Phase 0` → `Phase 5`. Mọi quyết định có thể đảo ngược được đánh dấu rõ trong từng ADR.
