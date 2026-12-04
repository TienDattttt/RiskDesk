# 06 — Giao thức Điều phối Đội Agent (`Orchestrator ↔ Coder ↔ Adversarial Reviewer Debate Loop`)

Tài liệu này định nghĩa **quy trình vận hành bắt buộc** để triển khai [`05-TASKS.md`](./05-TASKS.md) bằng đội coding agent theo vòng lặp **tự tranh biện có bằng chứng đến khi đạt chuẩn**, tuyệt đối không rơi vào bẫy **pass ảo, mock lạm dụng, lan man, tự xác nhận hay ảo giác**.

---

## 1. Cấu trúc Vai trò & Ranh giới Quyền hạn

| Vai trò | Ngữ cảnh đầu vào (Context Isolation) | Quyền hạn | Điều CẤM tuyệt đối |
|---|---|---|---|
| **1. Orchestrator** (Điều phối viên trưởng) | Đọc `02-DOMAIN-RESEARCH-AND-ADR.md`, `03-SPEC.md`, `04-REFACTOR-PLAN.md`, `05-TASKS.md`, `07-VERIFICATION-AND-ANTI-FAKE-GATES.md`, git status & toàn bộ Evidence Packet. | Chia task theo DAG, cấp phát `Files` allowlist, mở phiên tranh biện, chạy lại lệnh verify độc lập, ra quyết định cuối `ACCEPT` / `REJECT` / `ESCALATE_TO_HUMAN`. | **Không** tự viết code thay Coder trong cùng vai trò thẩm định; **không** chấp nhận lời khẳng định không kèm stdout/exit code thật; **không** tự ý đổi ADR/SPEC. |
| **2. Coder Agent** (Kỹ sư triển khai) | Nhận **duy nhất 1 Task (`T-xxx`)**, trích đoạn `INV-*` liên quan, danh sách `Files:` allowlist, và `07-VERIFICATION-AND-ANTI-FAKE-GATES.md`. | Đọc code liên quan, viết test đỏ (RED), viết mã tối thiểu (GREEN), chạy lệnh verify thật, trả **Coder Evidence Packet**, phản hồi khi bị Reviewer phản biện. | **Không** sửa file ngoài `Files:`; **không** tự thêm feature ngoài Spec; **không** dùng mock/SQLite/override để né lỗi stack thật; **không** sửa test để khớp bug (như lỗi `test_reporting.py:81`). |
| **3. Adversarial Code & Security Reviewer** (Phản biện Kỹ thuật) | **Phiên hoàn toàn sạch (fresh context)** — chỉ nhận: `03-SPEC.md`, block `T-xxx`, `07-VERIFICATION-AND-ANTI-FAKE-GATES.md`, `git diff`, và raw test output của Coder. **Không** xem suy nghĩ nội tâm của Coder. | Kiểm tra vi phạm `INV-*`, săn lùng mock/fake pass/silent skip/race condition/security flaw/scope drift; được phép chạy probe đọc/kiểm thử cô lập để bác bỏ lập luận của Coder; trả **Reviewer Verdict Packet**. | **Không** tự sửa code; **không** phê duyệt xã giao ("looks good"); mọi phản đối phải chỉ rõ `file:line`, `INV-*`/`GATE-*` bị vi phạm và cách tái hiện. |
| **4. Domain Reviewer (Finance / Model Risk / End-User UX)** | Chỉ kích hoạt bắt buộc cho các task tài chính, ML, PDF, UI (`T-011`, `T-012`, `T-014`..`T-023`). Phiên sạch độc lập. | Kiểm tra tính hợp lý tài chính (VAS, Altman, peer, dấu, đơn vị), Model Risk (leakage, calibration, metrics trung thực), và luồng người dùng cuối. | **Không** chấp nhận số liệu đẹp do leakage hay bỏ baseline; **không** bịa yêu cầu pháp lý ngoài nguồn đã trích dẫn. |

---

## 2. Máy Trạng thái Vòng lặp Thực thi (`Task State Machine`)

```mermaid
stateDiagram-v2
    [*] --> DISPATCHED: Orchestrator chọn T-xxx đủ phụ thuộc
    DISPATCHED --> RED_VERIFIED: Coder viết test mới + chứng minh FAIL trên code cũ
    RED_VERIFIED --> GREEN_SUBMITTED: Coder cài đặt + chạy Verify thật (0 skip) + nộp Evidence Packet
    GREEN_SUBMITTED --> UNDER_REVIEW: Orchestrator gửi diff + Spec cho Reviewer (fresh context)

    UNDER_REVIEW --> ORCHESTRATOR_GATE: Reviewer(s) = PASS
    UNDER_REVIEW --> DEBATE_ROUND: Reviewer(s) = CONTESTED (có bằng chứng cụ thể)

    DEBATE_ROUND --> GREEN_SUBMITTED: Coder chấp nhận & sửa code/test + chạy lại Verify thật
    DEBATE_ROUND --> ORCHESTRATOR_ARBITRATE: Coder phản biện có bằng chứng kỹ thuật ngược lại

    ORCHESTRATOR_ARBITRATE --> DEBATE_ROUND: Orchestrator bác phản biện Coder (yêu cầu sửa)
    ORCHESTRATOR_ARBITRATE --> UNDER_REVIEW: Orchestrator xác nhận bằng chứng Coder, yêu cầu Reviewer đối chất lại
    ORCHESTRATOR_ARBITRATE --> ESCALATED: Đạt trần 3 vòng tranh biện hoặc phát hiện lỗ hổng Spec/ADR

    ORCHESTRATOR_GATE --> ACCEPTED: Orchestrator tự chạy Verify độc lập + kiểm GATE-01..10 đều PASS
    ORCHESTRATOR_GATE --> DEBATE_ROUND: Orchestrator phát hiện pass ảo / thiếu gate / drift

    ACCEPTED --> [*]: Commit nguyên tử + mở khóa task kế tiếp
    ESCALATED --> [*]: Dừng task, báo Human Owner kèm toàn bộ bằng chứng
```

---

## 3. Quy tắc Tranh biện Chống Ảo giác & Chống Vòng lặp Vô hạn

### 3.1 Luật sắt của Vòng Tranh biện (`Debate Rules`)
1. **Bằng chứng là trọng tài duy nhất:**
   - Lập luận kiểu *"tôi nghĩ thế này sạch hơn"*, *"có lẽ hoạt động"*, *"chắc không sao"* bị **loại ngay**.
   - Phản đối hợp lệ bắt buộc chứa đủ 4 trường: `(1) Mã INV-* hoặc GATE-* vi phạm`, `(2) file:line trong diff`, `(3) Kịch bản/input làm vỡ bất biến`, `(4) Hành vi thực tế vs kỳ vọng`.
2. **Cấm thỏa hiệp bằng cách hạ chuẩn test:**
   - Nếu test fail trên SQL Server/Redis/Playwright thật, **cấm tuyệt đối** Coder đề xuất "chuyển sang mock để ổn định CI" và **cấm tuyệt đối** Reviewer đồng ý hạ chuẩn. Phải sửa nguyên nhân gốc trong code hoặc môi trường test thật.
3. **Cấm sửa lan man trong lúc fix review:**
   - Mỗi lần sửa theo phản biện chỉ được đụng vào vùng gây lỗi; Orchestrator kiểm tra `git diff --name-only` sau mỗi vòng — phát hiện file ngoài `Files:` allowlist lập tức trả `REJECT (SCOPE_DRIFT)`.
4. **Giới hạn vòng tranh biện (`MAX_ROUNDS = 3`):**
   - Vòng 1: Reviewer chỉ lỗi → Coder sửa hoặc phản biện có bằng chứng.
   - Vòng 2: Reviewer kiểm lại diff mới + chứng cứ chạy thật; nếu vẫn bất đồng, Orchestrator đọc trực tiếp code + chạy probe trung lập để phân xử.
   - Vòng 3 (tối hậu): Nếu vẫn chưa hội tụ (thường do xung đột Spec chưa lường hết), Orchestrator **dừng ngay lập tức** và phát `ESCALATE_TO_HUMAN` kèm tóm tắt 2 phía (không để agent vòng lặp 10 lượt tự thuyết phục nhau thỏa hiệp sai!).

---

## 4. Hợp đồng Gói Dữ liệu Giữa Các Agent (Bắt buộc đúng khuôn mẫu)

### 4.1 `TASK_DISPATCH_BRIEF` (Orchestrator → Coder)
```yaml
task_id: "T-010"
base_commit: "<sha hiện tại>"
allowed_files:
  - "backend/app/modules/admin/schemas.py"
  - "backend/app/modules/admin/service.py"
  - "backend/app/modules/admin/router.py"
  - "backend/app/modules/model_versions/runtime.py"
  - "backend/app/main.py"
  - "backend/scripts/register_model.py"
  - "backend/tests/modules/test_admin.py"
spec_invariants: ["INV-08", "ARCH-001", "ARCH-003"]
forbidden_actions:
  - "Không sửa file ngoài allowed_files"
  - "Không dùng mock cho SQL Server hoặc Redis"
  - "Không thêm tính năng ngoài T-010"
required_commands:
  - "pytest backend/tests/modules/test_admin.py -v --junitxml=tmp-t010.xml"
```

### 4.2 `CODER_EVIDENCE_PACKET` (Coder → Orchestrator)
```markdown
## Coder Evidence Packet — T-xxx (Round N)
1. **Changed Files (`git diff --name-only`):** [liệt kê nguyên văn, 100% nằm trong allowed_files]
2. **RED Phase Proof (chạy TRƯỚC khi sửa implementation):**
   - Command: `...`
   - Exit code: `1` (hoặc non-zero)
   - Failure excerpt (nguyên văn 5–15 dòng chứng minh fail đúng nguyên nhân, không phải lỗi syntax/import)
3. **Implementation Summary:** [mapping 1-1 mỗi thay đổi với `INV-*`]
4. **GREEN & Full Verification Proof (chạy SAU lần sửa cuối cùng):**
   - Command 1: `...` | Exit code: `0` | Passed: `X`, Failed: `0`, Skipped: `0`
   - Command 2: `...` | Exit code: `0` | ...
5. **Anti-Fake Self-Check (`GATE-01..10`):**
   - Không có `mock`/`MagicMock`/`monkeypatch` thay DB/Redis/Auth/Celery: [xác nhận + lệnh grep output rỗng]
   - Không có `skipTest`/`pytest.skip`/nhánh `if path.exists():` im lặng: [xác nhận]
6. **Known Residual Risks / Scope Questions:** [ghi "None" hoặc nêu rõ, cấm giấu]
```

### 4.3 `REVIEWER_VERDICT_PACKET` (Reviewer → Orchestrator)
```markdown
## Reviewer Verdict Packet — T-xxx (Round N)
- **Reviewer Role:** [Code & Security Reviewer | Finance / Model Risk / UX Reviewer]
- **Verdict:** `PASS` | `CONTESTED`
- **Blocking Findings (bắt buộc rỗng nếu Verdict = PASS):**
  - `[F-01]` **Rule:** `INV-xx` / `GATE-xx` | **Location:** `path/to/file.py:123`
    - **Defect:** [mô tả cụ thể]
    - **Falsification / Repro:** [input cụ thể hoặc lệnh chạy chứng minh]
    - **Required Fix:** [yêu cầu tối thiểu, rõ ràng]
- **Anti-Fake Audit:**
  - Verified RED failed for right reason: `YES / NO`
  - Verified zero banned mocks/shims/silent skips in diff: `YES / NO`
  - Verified diff stays strictly within `allowed_files`: `YES / NO`
  - Verified real assertions (not tautological): `YES / NO`
- **Non-Blocking Notes:** [tối đa 3 dòng, không làm tắc task]
```

### 4.4 `ORCHESTRATOR_ACCEPTANCE_RECORD` (Orchestrator lưu vào Nhật ký Tiến độ)
Orchestrator chỉ được ghi `ACCEPTED` và cho commit khi **TỰ MÌNH** kiểm tra đủ 5 bước:
1. `git diff --name-only` là tập con của `allowed_files`.
2. Toàn bộ Reviewer được phân công trả `Verdict: PASS` ở vòng hiện tại (không dùng `PASS` của vòng cũ sau khi Coder sửa thêm code!).
3. **Orchestrator tự chạy lại trực tiếp** ít nhất toàn bộ `required_commands` + bộ quét chống mẫu cấm (`GATE-03`), đọc nguyên văn exit code `0` và `skipped == 0`.
4. Kiểm tra OpenAPI sync (`npm run generate:api` không tạo diff thừa) nếu có thay đổi router/schema backend.
5. Tạo commit nguyên tử theo chuẩn `fix(scope): ... (T-xxx)` / `feat(scope): ... (T-xxx)` và cập nhật trạng thái task.

---

## 5. Khung Prompt Chuẩn chống Ảo giác cho Từng Vai trò

### Prompt Khóa cho Coder Agent
> *"Bạn là Coder Agent thực thi duy nhất task `T-xxx`. Nguồn chân lý duy nhất là `refactor-docs/03-SPEC.md` (các `INV-*` được gán), block `T-xxx` trong `refactor-docs/05-TASKS.md`, và `refactor-docs/07-VERIFICATION-AND-ANTI-FAKE-GATES.md`. Cấm sửa bất kỳ file nào ngoài `allowed_files`. Bắt buộc chạy và lưu output RED (fail đúng lỗi trên code cũ) trước khi sửa implementation. Cấm tuyệt đối mock DB/Redis/Auth/Celery, cấm silent skip, cấm dùng SQLite thay SQL Server, cấm bịa tên hàm/cột không tồn tại trong repo. Trước khi nộp `CODER_EVIDENCE_PACKET`, bạn phải chạy tươi lại tất cả lệnh verify sau lần sửa cuối."*

### Prompt Khóa cho Adversarial Reviewer Agent
> *"Bạn là Adversarial Reviewer độc lập đánh giá task `T-xxx`. Nhiệm vụ của bạn là TÌM CÁCH BÁC BỎ giải pháp của Coder bằng bằng chứng kỹ thuật, không phải khen ngợi. Kiểm tra mọi dòng trong `git diff` với `03-SPEC.md`, `05-TASKS.md` và 10 cổng `GATE-01`..`GATE-10` trong `07-VERIFICATION-AND-ANTI-FAKE-GATES.md`. Đặc biệt săn tìm: (1) pass ảo do `skip` hoặc nhánh `if exists()` im lặng, (2) mock/override lén bỏ qua SQL Server/Redis/JWT/AuditMiddleware, (3) test tự chứng minh hoặc copy công thức bug, (4) lỗi biên tài chính/kế toán/thời gian/concurrency, (5) sửa ngoài `allowed_files` hoặc thiếu `generated-api.ts` sync. Nếu phát hiện dù chỉ 1 lỗi chặn, trả `CONTESTED` kèm `file:line` và kịch bản tái hiện cụ thể."*
