# Chuẩn quyền PWA — phạm vi đã được người dùng phê duyệt

Chỉ nhánh `codex/mobile-pwa`; chỉ Staging/test cách ly. Không đổi UI, mô hình, thuật toán, dữ liệu nghiệp vụ, schema/role DB hay Production.

1. Giữ cơ chế hiện có: khách chỉ công khai; viewer/analyst cùng là thành viên; admin quản trị. Mã role DB không đổi, đăng ký mặc định analyst.
2. Bổ sung kiểm thử HTTP trực tiếp cho toàn bộ route riêng tư và admin; kiểm tra đăng ký/chỉnh hồ sơ không tự nâng quyền, JWT sửa trái phép, tài khoản bị vô hiệu và phiên bị thu hồi.
3. Kiểm tra quyền sở hữu danh sách, cảnh báo, bộ lọc, báo cáo và hồ sơ dự báo; người được phân công chỉ có quyền giới hạn hiện tại. Không giả định admin tự động sở hữu dữ liệu riêng của người khác.
4. Tái sử dụng kiểm tra frontend/routing hiện có; chỉ sửa điểm lệch nếu kiểm thử chỉ ra, không dựng hệ thống quyền mới.
5. Chạy ma trận mới và các hồi quy bảo mật có liên quan, frontend tests/TypeScript; ghi bằng chứng và commit trên nhánh PWA. Chờ phê duyệt riêng trước mọi tích hợp Production.

Giới hạn kiểm thử: SQL chỉ trong database dùng một lần, Redis DB dành riêng; fixture từ chối database ứng dụng/hệ thống. Không gửi email thật. Các kết quả từ kiểm toán trước là nền đối chiếu, không thay thế kết quả lượt này.
