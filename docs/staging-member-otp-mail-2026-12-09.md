> Historical Staging milestone only; not current release instructions. Use [final validation](final-release-validation.md). Production uses its own credential and approved rate limits; do not enable or alter Staging mail based on this archived note.

# OTP thật cho thành viên trên Staging

Theo phê duyệt mới của chủ hệ thống, Staging đã chuyển từ hộp thư thu thử sang **gửi OTP thật liên tục cho các tài khoản đang hoạt động có email thật**. Không còn allowlist một địa chỉ, ngân sách UAT 3 thư hoặc thời hạn 10 phút. Không tự khôi phục chế độ thu thử sau kiểm thử.

- Preview giữ nguyên: https://riskdesk-eu5bmgi50-pth-aimy04s-projects.vercel.app
- Quên mật khẩu gửi tới email tài khoản đã đăng ký; đổi mật khẩu gửi tới email của phiên đã đăng nhập. Không thay đổi phân quyền, đăng nhập thường hoặc dữ liệu nghiệp vụ.
- Người dùng không cần cài lại PWA. Nếu vừa yêu cầu mã trước khi chuyển chế độ, đợi đủ 60 giây rồi gửi lại để nhận mã mới.
- Tài khoản thử cũ bị vô hiệu vẫn không nhận OTP; không tự kích hoạt các tài khoản này.

## Cấu hình và bảo vệ

Riêng dịch vụ SMTP dùng `STAGING_MAIL_MODE=members_otp`, image `riskdesk-pwa-smtp:members-7d57464`. API và worker vẫn giữ image/container cũ. Cấu hình được lưu trong `.env.stage`, nên tiếp tục hoạt động sau khi dịch vụ khởi động lại.

Tái sử dụng App Password riêng đã nhập an toàn; chỉ container SMTP mount đọc tệp bí mật. Kết nối Gmail `smtp.gmail.com:587`, STARTTLS kiểm tra chứng chỉ, người gửi `RiskDesk <riskdesksupport@gmail.com>`. Không đưa bí mật vào Git, frontend, tham số dòng lệnh hoặc log.

Giữ các giới hạn OTP backend hiện có: mã 5 phút, tối đa 5 lần sai, gửi lại sau 60 giây, giới hạn email/tài khoản/IP và thu hồi phiên cũ khi đổi mật khẩu. Thêm ngân sách gửi bền vững: mỗi email 5 lượt/giờ và 10 lượt/ngày; toàn Staging 40 lượt/giờ, 200 lượt/ngày. Lượt gửi được giữ trước khi liên lạc Gmail, không hoàn lại nếu lỗi không rõ trạng thái; khởi động lại không xóa ngân sách.

OTP gửi tới địa chỉ thật không còn được lưu bản sao trong hộp thư thu thử. Bộ đếm chỉ lưu mã HMAC của địa chỉ và số lượt, không chứa email nguyên văn, OTP hoặc nội dung thư. Địa chỉ giả như `*.test` và thư ngoài phạm vi OTP vẫn dùng hộp thư riêng; hộp thư thu thử đầy không chặn OTP thật.

## Kiểm chứng

- 35/35 kiểm thử chính sách SMTP, bí mật và cấu hình đạt trên máy phát triển và image SMTP chạy cách ly, không có mạng.
- CI job `staging-mail` đạt, frontend đạt. CI hồi quy tổng thể: https://github.com/TienDattttt/RiskDesk/actions/runs/48231473400.
- Chỉ tạo lại container SMTP; xác minh container API/worker giữ nguyên, dấu vân tay Production không thay đổi.
- Trạng thái SMTP sau triển khai: `members_otp`, hoạt động; bộ đếm ban đầu 0/200 lượt/ngày.
- Gmail STARTTLS và xác thực App Password đạt. Đã đăng ký tài khoản thành viên thử mới, nhận 201; gọi đổi mật khẩu và quên mật khẩu qua Preview nhận 200, Gmail chấp nhận cả 2 thư tới địa chỉ phụ Gmail không nằm trong allowlist cũ. Không có bản sao OTP thật trong hộp thư thu thử. Chỉ tài khoản thử riêng được vô hiệu sau kiểm tra; không sửa tài khoản thành viên thực tế.
- Bộ đếm tổng quan sau thử: 3 lượt gửi, 3 thư được Gmail chấp nhận (bao gồm yêu cầu khác trong lúc thử). Người dùng đã xác nhận nhận OTP và đổi mật khẩu thành công trên iPhone bằng tài khoản thành viên mới.

## Tắt hoặc quay lại

Đặt `STAGING_MAIL_MODE=capture` trong `.env.stage`, rồi tạo lại **riêng SMTP** bằng project `riskdesk-pwa-stage`. Để khôi phục hoàn toàn, cấu hình trước thay đổi được giữ tại `.env.before-member-mail` và `.compose.before-member-mail.yaml`. Không sửa main hoặc Production. Ngân sách UAT cũ và ngân sách gửi thành viên được giữ riêng; không xóa bộ đếm để vượt giới hạn.
