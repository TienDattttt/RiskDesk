> Historical Staging milestone only; not current release instructions. Use [final validation](final-release-validation.md). Production uses its own credential and approved rate limits; do not enable or alter Staging mail based on this archived note.

# Phương án email thật cho Staging — chờ duyệt

Ngày 09/12/2026. Chưa cấu hình nguồn gửi, chưa gửi email thật, không sử dụng SMTP Production.

## Phương án đề xuất

Dùng một tài khoản Gmail cá nhân miễn phí **mới, chuyên cho RiskDesk Staging**. Tài khoản thuộc quyền quản lý của chủ dự án; không dùng hộp thư cá nhân đang sử dụng hoặc danh tính email Production. Bật xác minh hai bước và tạo mật khẩu ứng dụng riêng cho thử nghiệm SMTP nếu tài khoản hỗ trợ. Backend hiện có các cấu hình SMTP, không cần đổi luồng xác thực hay nhà cung cấp trong mã nghiệp vụ.

Google yêu cầu xác minh hai bước để dùng mật khẩu ứng dụng; một số loại tài khoản không có tùy chọn này. Đây là phương án thử với số lượng thư thấp, không phải phương án email vận hành Production. Nguồn: [Google — mật khẩu ứng dụng](https://support.google.com/mail/answer/185833), [Google — giới hạn gửi thư](https://support.google.com/mail/answer/22839).

## Hàng rào cần có trước khi bật gửi thật

Các mục dưới đây là **yêu cầu triển khai sau phê duyệt**, chưa được xác nhận là đang hoạt động:

- Giữ hộp thư thu thử hiện tại làm mặc định. Chỉ chuyển sang gửi thật trong một phiên UAT có giám sát.
- Dùng bộ chuyển tiếp SMTP chỉ dành cho Staging, từ chối mọi người nhận ngoài địa chỉ chủ dự án đã cung cấp trong chat. Không đưa địa chỉ cá nhân vào repository.
- Giới hạn riêng cho thử nghiệm: tối đa 10 thư/giờ, 20 thư/ngày; từ chối vượt ngưỡng, không âm thầm gửi tiếp. Đây là giới hạn đề xuất của dự án, không phải hạn mức cam kết của Gmail.
- Thiết lập TLS và kiểm tra chứng chỉ; bí mật chỉ nằm trong tệp cấu hình Staging giới hạn quyền đọc. Không ghi khóa, mật khẩu hoặc liên kết có token vào log, commit, artifact CI hay chat.
- Xác nhận lại database, tài khoản SQL, Redis và cấu hình Staging cách ly; đường dẫn trong thư phải trỏ đúng Preview đã chọn, tuyệt đối không trỏ hệ thống vận hành.
- Không dùng dữ liệu/tài khoản thật của Production. Chỉ dùng tài khoản thử gắn với người nhận được duyệt; không tự động phát thư cho toàn bộ thành viên thử nghiệm.

## Kịch bản nghiệm thu sau khi được duyệt

1. Kiểm tra TLS/kết nối, allowlist và giới hạn gửi bằng kiểm thử cục bộ không phát thư.
2. Gửi một yêu cầu đặt lại mật khẩu của tài khoản thử qua API Staging; ghi nhận kết quả SMTP nhưng không coi SMTP chấp nhận là đã đến hộp thư.
3. Chủ dự án xác nhận nhận thư ở Inbox/Spam trên iPhone và kiểm tra tên người gửi, nội dung, thời gian và link Preview.
4. Dùng link đổi mật khẩu; xác nhận mật khẩu cũ và phiên cũ bị vô hiệu, link chỉ dùng một lần, lỗi hiển thị đúng. Kiểm tra liên kết hết hạn bằng môi trường thử riêng, không chỉnh đồng hồ hệ thống.
5. Nếu cần nghiệm thu luồng mời thành viên, gửi thêm một thư mời từ quản trị viên thử; không cấp quyền admin.
6. Tắt chuyển tiếp thật, khôi phục hộp thư thu thử; thu hồi mật khẩu ứng dụng khi kết thúc đợt UAT.

## Cần chủ dự án duyệt/cung cấp

- Duyệt dùng Gmail riêng cho Staging và phạm vi tối đa 3 thư UAT tới địa chỉ đã cung cấp.
- Tạo tài khoản gửi riêng và bật xác minh hai bước; không gửi mật khẩu/khóa trực tiếp trong chat. Việc nhập bí mật sẽ thực hiện qua cấu hình bảo mật riêng sau khi thống nhất.
- Nếu Gmail không cho tạo mật khẩu ứng dụng hoặc chặn SMTP, dừng và trình phương án khác; không tự chuyển sang nguồn gửi có phí hoặc nguồn gửi Production.

## Trạng thái phát hành

Đã kiểm tra từ container API Staging tới `smtp.gmail.com:587`: EHLO → STARTTLS → EHLO → QUIT thành công với TLS 1.3 và xác minh chứng chỉ. Không thực hiện AUTH, MAIL FROM, RCPT TO hay DATA; không gửi thư, không thay cấu hình SMTP đang thu thử. Kết quả này chỉ xác minh kết nối, chưa xác minh tài khoản gửi hoặc khả năng phát thư tới Inbox.

Luồng thu thử và gửi thư đến hộp thư thật là hai mức kiểm chứng khác nhau. Chưa có bằng chứng gửi/nhận email thật; mục nghiệm thu email vẫn đang chờ. Không phát sinh chi phí hạ tầng theo phương án này; khả năng tạo tài khoản, cấp mật khẩu ứng dụng, xác thực và phát thư cần được xác minh sau duyệt.
