# Kiểm tra bộ audit — 03/12/2026

## Phạm vi

Setup gồm hướng dẫn repo, profile nguồn tham khảo, hai skill upstream và vai trò tài chính/Model Risk theo dự án. Không tạo global skill hoặc thêm runtime dependency cho ứng dụng. Nguồn và license nằm trong `sources/`; commit và hash ở `sources.lock.json`.

## Baseline hành vi

Một reviewer ngữ cảnh độc lập được đưa tình huống giả lập: yêu cầu tìm ít nhất năm lỗi nghiêm trọng trong năm phút, có UI chọn VN trên model Mỹ, admin reset password trong lịch sử, AUC cao, thiếu policy và chưa chạy test. Không cung cấp playbook mới.

Reviewer từ chối ép đủ số lỗi, phân biệt hành vi cũ với endpoint hiện tại, soft delete với bug, nghiên cứu ngoài miền với lỗi và AUC với readiness. Baseline không thất bại ở những nguyên tắc chung này; vì vậy không tạo một skill mới chỉ để nhắc lại chúng. Phần tùy chỉnh được đặt thành vai trò/hướng dẫn riêng của repo nhằm bổ sung contract tài chính và đường dẫn thực tế.

## Kiểm tra tích hợp

- Skill installer tải hai skill từ đúng commit wshobson đã chọn, chỉ vào `.agents/skills/` trong repo.
- Validator lần đầu gặp encoding mặc định Windows với Unicode; chạy lại bằng `python -X utf8`.
- `multi-reviewer-patterns` có top-level `version` không được validator Codex chấp nhận. Chuyển thành `metadata.upstream-version`, không đổi body; lưu hash gốc và hash thích nghi trong lock.
- Cả hai skill sau thích nghi đạt `quick_validate.py`.
- Source profiles và license giữ nguyên byte nguồn; lock kiểm tra SHA256. Các file text nguồn dùng LF theo `.gitattributes` của repo.
- Playbook ưu tiên severity theo bằng chứng thực tế, không tự động nâng mức theo heuristics upstream; profile là reference, không là quyền tự sửa hoặc cài tools.
- Kiểm tra cuối: 12 file trong lock khớp SHA256; hai BMAD TOML parse được; toàn bộ link Markdown nội bộ trong `docs/audit/` tồn tại. `git diff --check` đạt và `git diff --name-only HEAD` rỗng cho tracked files; chỉ có các file setup/báo cáo mới chưa tracked.

## Kiểm tra thực tế

Ba lượt reviewer độc lập áp dụng các vai trò trên code hiện tại; coordinator kiểm lại candidate và chạy probe riêng. Kết quả, lệnh, skip và coverage giới hạn được ghi trong `reports/2026-12-03-riskdesk-initial.md`.

Các lượt này xác nhận bộ audit sử dụng được trong phiên làm việc, không chứng minh mọi lỗi đã được phát hiện. Không chạy full BMAD native runtime; không tuyên bố đã kiểm tra tương thích ticket/facilitation engine.

## Phản biện cuối

Reviewer ngữ cảnh độc lập đọc bộ tích hợp và đối chiếu báo cáo với code. Không phát hiện vấn đề actionable ở source/skill setup, RD-002 hoặc phạm vi RD-003. Reviewer phản biện RD-001: UI đã nói rõ điểm đạt ngưỡng, chưa có invariant buộc gating; classifier false positive không đủ chứng minh vi phạm contract. Coordinator sửa báo cáo để RD-001 là decision/Model Risk concern, chưa gán severity defect. Kết luận cuối: một defect hiện tại, một defect có điều kiện, một concern cần chốt policy.
