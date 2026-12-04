# Audit RiskDesk

Bộ audit trong phạm vi repo, theo lựa chọn của người dùng ngày 03/12/2026: BMAD cho nghiệp vụ/kiến trúc; wshobson cho kỹ thuật; vai trò riêng cho tài chính và Model Risk.

Đây là tích hợp dựa trên tài liệu vai trò upstream được ghim commit, không phải cài toàn bộ BMAD runtime, engine facilitation hoặc hệ thống ticket. Các profile là đầu vào cho reviewer; bộ điều phối của phiên làm việc thực thi việc chia vai. Không chạy installer hoặc hành động sửa code được gợi ý trong profile khi chỉ được yêu cầu audit.

## Cách dùng

Yêu cầu: `Audit RiskDesk theo docs/audit/README.md, ưu tiên nghiệp vụ và logic, chỉ báo cáo, chưa sửa code.`

Trước khi review, ghi branch, HEAD, trạng thái working tree và phạm vi. Đọc README, endpoint, service, model/schema, UI và test liên quan. Nếu repo đang có thay đổi của người dùng, ghi rõ và review trạng thái đó; không reset hoặc checkout đè.

## Các vai trò

| Vai trò | Nguồn cần đọc | Phạm vi RiskDesk |
|---|---|---|
| Business Analyst | [BMAD Mary](sources/bmad/analyst.toml) | Mục đích nghiệp vụ, actor, quyền sở hữu, luồng/trạng thái, ngoại lệ và giả định sản phẩm. |
| System Architect | [BMAD Winston](sources/bmad/architect.toml) | Hợp đồng giữa module, SQL/Redis/Celery, model registry, dữ liệu nhất quán và vận hành. |
| Code / QA reviewer | [wshobson](sources/wshobson/code-reviewer.md) | Logic hiện hành, điều kiện biên, tương thích API/UI, khả năng tái hiện và khoảng trống test. |
| Security reviewer | [wshobson](sources/wshobson/security-auditor.md) | Auth, phân quyền server, ownership, token, download/report, job và audit log. |
| Performance reviewer | [wshobson](sources/wshobson/performance-engineer.md) | Đường truy vấn, cache, job, concurrency, bộ nhớ và tính toán inference. Chỉ gọi là nghẽn đã đo khi có số đo. |
| Finance reviewer | [Vai trò tài chính](roles/finance.md) | Công thức, BCTC, dấu, đơn vị, kỳ báo cáo, nhóm doanh nghiệp, peer và Altman. |
| Model Risk reviewer | [Vai trò Model Risk](roles/model-risk.md) | Nhãn, temporal split, leakage, metric, threshold, độ phù hợp thị trường và diễn giải output. |
| Independent challenger | Hợp đồng phát hiện bên dưới | Kiểm tra lại phát hiện sau các lượt độc lập, loại kết luận thiếu cơ sở hoặc trùng gốc. |

Các skill bổ trợ upstream đã cài tại `.agents/skills/code-review-excellence/` và `.agents/skills/multi-reviewer-patterns/`; đọc đúng phần cần dùng. Profile `model` trong nguồn không ép thay model của phiên làm việc. Giữ model phiên hiện tại trừ khi người dùng yêu cầu khác.

Adapter Codex: `version` của skill multi-reviewer được chuyển vào `metadata.upstream-version` để đúng frontmatter được hỗ trợ; lock ghi hash gốc và bản thích nghi. Quy tắc severity của playbook này thay cho quy tắc lấy severity cao nhất hoặc tự động nâng mức trong nguồn upstream: coordinator đánh giá theo tác động và bằng chứng thực tế.

## Thực thi

1. Lập bản đồ actor–chức năng–dữ liệu; phân biệt yêu cầu đã công bố, hành vi code và giả định reviewer.
2. Khi có hỗ trợ và được phép chia agent, chia các phạm vi đọc độc lập: nghiệp vụ/quyền; kiến trúc/dữ liệu/vận hành; tài chính/ML. Mỗi phạm vi dùng các vai trò tương ứng, không giả vờ mỗi vai trò là một chuyên gia độc lập nếu thực tế cùng một reviewer. Reviewer không sửa file hoặc dùng DB thật.
3. Theo từng luồng, đối chiếu UI → payload → dependency quyền → service → SQL/artifact → response → diễn giải UI/report. Bao phủ lỗi hiện hữu, không chỉ code mới so với main.
4. Reviewer trả candidate kèm cách bác bỏ. Coordinator mở lại đúng code và kiểm tra những giả thuyết cạnh tranh. Khi cần, dùng payload tính tay, pure function hoặc DB/container kiểm thử riêng. Không chạy destructive tests khi chưa xác định DB hoàn toàn biệt lập.
5. Viết báo cáo tiếng Việt tại `docs/audit/reports/YYYY-MM-DD-<scope>.md`: snapshot, coverage, phát hiện ưu tiên, quyết định cần chốt, hạn chế đã biết, lệnh kiểm chứng và phần chưa chạy.

Không ép số lượng phát hiện. Không cần đồng thuận bằng biểu quyết; bằng chứng quyết định kết luận. Lượt đầu là audit có phạm vi, không chứng nhận toàn bộ hệ thống an toàn hoặc nghiệp vụ hoàn chỉnh.

## Hợp đồng cho từng phát hiện

- ID, tiêu đề, mức độ P0/P1/P2/P3, vai trò phát hiện và mức tin cậy.
- Phân loại: **defect** (sai invariant/contract có cơ sở), **decision** (chưa chốt policy), **limitation** (phạm vi nghiên cứu đã biết), **hypothesis** (chưa xác minh).
- Actor và trigger cụ thể; expected kèm cơ sở; actual.
- Bằng chứng `file:line`, endpoint hoặc phép tính; mã commit được review.
- Tác động và phạm vi; điều kiện để xảy ra; kết quả kiểm chứng hoặc lý do chưa chạy.
- Giải thích thay thế đã kiểm tra; cách sửa đề xuất và regression scenario.

P0: khẩn cấp gây tổn hại nghiêm trọng, có đường xảy ra rõ ràng. P1: sai quyết định nghiệp vụ quan trọng hoặc lộ/ghi trái phép dữ liệu. P2: sai chức năng hoặc vận hành có tác động giới hạn. P3: lỗi nhỏ. Confidence tách biệt severity. Không gán severity cho một quyết định chưa chốt như thể đã có lỗi.

Ví dụ: admin reset mật khẩu không tự động là lỗ hổng; phân biệt xem mật khẩu, đặt lại, buộc đổi, thu hồi phiên và audit. Model có AUC cao không tự động sẵn sàng dùng cho thị trường mới. DELETE thực hiện soft delete có thể là thiết kế hợp lệ. Đơn vị chưa xác minh là hạn chế đã biết, nhưng luồng cho nhập tiền tùy ý rồi khẳng định xác suất có thể là defect mới nếu có bằng chứng.

## Nguồn và cập nhật

[sources.lock.json](sources/sources.lock.json) ghi repo, đường dẫn, commit và SHA256 các bản gốc; giữ nguyên license kèm nguồn. Nguồn upstream không được sửa tại chỗ; điều chỉnh cho RiskDesk nằm ở playbook/roles. Chỉ cập nhật nguồn khi có chủ đích, kiểm tra lại diff và hash. Các skill cài thêm có bản sao license wshobson trong `sources/wshobson/LICENSE`.
