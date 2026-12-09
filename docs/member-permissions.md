# Chuẩn quyền RiskDesk theo PWA

Phạm vi: nhánh `codex/mobile-pwa`; Staging/test SQL và Redis cách ly. Chưa áp dụng Production, không migration hoặc đổi role/tài khoản Production.

| Nhóm sản phẩm | Mã lưu trong DB | Quyền |
|---|---|---|
| Người dùng/khách | Chưa có phiên | Giới thiệu, hướng dẫn cài đặt, tổng quan công khai, các luồng đăng nhập/đăng ký/khôi phục tài khoản |
| Thành viên | `viewer` hoặc `analyst` | Chức năng nghiệp vụ hiện có; dữ liệu cá nhân thuộc mình hoặc quyền phân công rõ ràng hiện có |
| Quản trị viên | `admin` | Quyền thành viên và quản trị hệ thống hiện có; không mặc nhiên sở hữu dữ liệu riêng của người khác |

Đăng ký mới, khi được bật bằng cấu hình, luôn tạo `analyst` (Thành viên). Request không được chọn role, owner, trạng thái kích hoạt hoặc phiên bản xác thực. `viewer` chỉ còn là mã tương thích, không còn nhóm nghiệp vụ chỉ đọc. Muốn thu hồi quyền sử dụng phải dùng cơ chế vô hiệu hóa tài khoản/thu hồi phiên hiện có.

## Thay đổi trong đợt chuẩn hóa

- Tái sử dụng nguyên cơ chế backend của PWA: xác thực JWT + thu hồi phiên, lấy người dùng/role hiện tại từ DB, kiểm tra admin và sở hữu tại service. Không dựng thêm hệ thống phân quyền hoặc thay đổi thuật toán/mô hình.
- Tách các điều kiện routing hiện có thành `frontend/src/lib/access-policy.ts`, dùng tại App/sidebar/admin gate; từ chối role cache không hợp lệ và admin deep link cho thành viên. Không đổi bố cục, style hoặc nội dung nghiệp vụ.
- Thêm ma trận HTTP và routing. Cập nhật các kỳ vọng kiểm thử cũ về đăng ký và US batch; release E2E tạo tài khoản legacy `viewer` bằng luồng cấp tài khoản của admin thay vì giả định đăng ký công khai tạo viewer.

## Kiểm thử và giới hạn

Ma trận HTTP chạy với `ENV=staging`, đăng ký bật và không SMTP, trên database dùng một lần được fixture bảo vệ. Các hồi quy vòng đời xác thực dùng chế độ test khi cần token thử, vẫn cùng database cách ly. Không có lời gọi hay thao tác SQL tới Production.

- Quét toàn bộ 79 tổ hợp method/path riêng tư: khách bị chặn 401, bao gồm API xác thực riêng tư.
- 13 tổ hợp API quản trị: cả `viewer` và `analyst` bị chặn 403; admin vẫn truy cập quản trị.
- Thành viên cũ và admin đăng nhập được, giữ mã DB; đăng ký mới là analyst; không tự nâng quyền qua đăng ký/hồ sơ/header/JWT sửa trái phép.
- Kiểm tra sở hữu danh sách/cảnh báo/bộ lọc/báo cáo/hồ sơ US; giữ giới hạn quyền người được phân công. Admin không được mặc nhiên đọc hồ sơ riêng của người khác.
- Kiểm tra token hết hạn, logout, đổi mật khẩu, kích hoạt/reset, tài khoản bị vô hiệu, yêu cầu token mới sau đổi quyền và bảo vệ admin hoạt động cuối cùng.

Kết quả: 21 bài backend liên quan đạt qua các lượt hồi quy và chạy lại sau sửa kỳ vọng cũ (18 bài đạt ở lượt chọn 19 bài, 1 bài US chạy lại đạt, 2 bài tương thích bổ sung đạt). Frontend 50/50 bài đạt; TypeScript và production build đạt. Lượt rà soát độc lập không phát hiện lỗi Important/Critical.

Không coi đây là chạy toàn bộ E2E nghiệp vụ hoặc nghiệm thu Safari/iPhone. Các phần business của release E2E chỉ được đồng bộ kỳ vọng quyền trong đợt này; workflow xác thực của chính script đó được gọi trực tiếp trong kiểm thử HTTP cách ly.

## Tích hợp Production sau này — cần phê duyệt riêng

1. Rà soát danh sách tài khoản `viewer`: khi rollout, họ sẽ có quyền thành viên như analyst; không còn phép hạ analyst thành viewer để chỉ đọc.
2. Giữ users, mã role và cơ chế mật khẩu/JWT hiện tại; không chép DB hoặc tài khoản thử sang Production. Triển khai backend và frontend đúng cùng chính sách.
3. Xác minh lại 401/403/404, đăng ký, sở hữu, thu hồi phiên, CORS và email bằng môi trường Staging trước khi chuyển traffic.
4. Sao lưu và chuẩn bị rollback cả frontend/backend. Rollback sang backend cũ sẽ làm viewer trở lại quyền cũ; phải coi đây là thay đổi chính sách, không chỉ đổi giao diện.
5. Chỉ triển khai Production sau phê duyệt riêng của người dùng.
