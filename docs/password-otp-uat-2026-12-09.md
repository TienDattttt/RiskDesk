# Xác thực mật khẩu bằng OTP — Staging

**Cập nhật vận hành:** Chủ hệ thống đã phê duyệt gửi OTP thật cho các thành viên đăng ký bằng email thật. Trạng thái hiện tại và giới hạn tại [OTP thật cho thành viên](staging-member-otp-mail-2026-12-09.md). Các nội dung về khôi phục thu thử/giới hạn 3 thư bên dưới là bằng chứng của phiên UAT ban đầu, không còn là chế độ gửi hiện tại.

Phạm vi: `codex/mobile-pwa`, Staging và Vercel Preview. Không thay đổi Production, phân quyền, dữ liệu nghiệp vụ hoặc mô hình dự báo.

## Bản thử

- Preview bàn giao: https://riskdesk-eu5bmgi50-pth-aimy04s-projects.vercel.app
- Frontend đã phát hành: `775a9d6`; backend riêng: `riskdesk-pwa-backend:otp-a094fb4`. Các luồng OTP đã UAT trên Preview `34d6c89`; bản bàn giao chỉ đổi một nhãn nhật ký khôi phục mật khẩu, không đổi mã xác thực. Preview bàn giao đã kiểm tra lại tài nguyên PWA, API và ba chế độ điều hướng WebKit.
- Backend kiểm tra cách ly đạt: database/tài khoản SQL riêng, không có quyền DDL/sysadmin hoặc truy cập database Production; Redis và storage riêng. Sáu container Production giữ nguyên dấu vân tay trước/sau triển khai.

| Trước | Hiện tại |
|---|---|
| Đặt lại mật khẩu bằng liên kết | Email → OTP → mật khẩu mới → đăng nhập lại |
| Đổi mật khẩu bằng mật khẩu hiện tại | Mật khẩu hiện tại → OTP tại email tài khoản → mật khẩu mới |
| Quản trị viên tạo liên kết đặt lại | Chỉ gửi hướng dẫn tự xác thực; không phát hành mã vượt qua OTP |
| Đăng nhập thông thường | Giữ nguyên, không yêu cầu OTP |

OTP ngẫu nhiên 6 chữ số, hiệu lực 300 giây, dùng một lần. Mã mới vô hiệu mã cũ; gửi lại sau 60 giây; tối đa 5 lần sai và có giới hạn theo tài khoản/email/IP. Redis lưu giá trị bảo vệ bằng HMAC, không lưu OTP nguyên văn. Mã xác nhận và quyền đặt mật khẩu ràng buộc tài khoản, mục đích, phiên khi đổi mật khẩu và phiên bản xác thực. Đổi mật khẩu tăng phiên bản xác thực để thu hồi các phiên cũ. Không cần migration database.

## SMTP thực tế và bí mật

Backend tiếp tục dùng `SMTP_HOST=smtp`, cổng `1025`, không TLS trên mạng Staging riêng. Mặc định thư được thu vào hộp thư riêng. Chỉ phiên UAT được bật thủ công mới chuyển tiếp tới Gmail `smtp.gmail.com:587`, STARTTLS kiểm tra chứng chỉ, người gửi `RiskDesk <riskdesksupport@gmail.com>`.

App Password do chủ hệ thống nhập tương tác, không gửi qua chat. Tệp trên máy chủ:
`/home/ubuntu/riskdesk-staging-20261208/deploy/staging/.secrets/gmail-uat.json`.
Thư mục root `0700`, tệp UID/GID `10001:10001`, quyền `0400`; chỉ mount đọc vào container SMTP tại `/run/secrets/gmail-uat.json`. Backend/frontend không nhận App Password. `.secrets` bị loại khỏi Git và build context. Thay tệp bằng công cụ nhập yêu cầu tạo lại riêng container SMTP trước khi bật phiên gửi thật.

Công cụ: `deploy/staging/configure_gmail_secret.py`; người vận hành chạy bằng SSH tương tác và sudo. Công cụ không bật gửi thư hoặc khởi động lại dịch vụ. Không đưa mật khẩu vào tham số dòng lệnh, biến môi trường frontend, `.env` backend hay log.

## Bằng chứng đã kiểm chứng

- Frontend: 66/66 unit tests; TypeScript, Vite build và kiểm tra manifest/service worker/icons đạt.
- Backend OTP: 18 kiểm thử với Redis thật và SQLite cho route; cùng 3 kiểm thử mailer và 2 kiểm thử quản trị, chạy lại trên image Staging đạt 23/23. Kiểm thử SQL Server được giữ riêng trong bộ hồi quy CI.
- Thư: 3 kiểm thử định dạng tiếng Việt, HTML và TLS; 2 kiểm thử quản trị không phát hành liên kết vượt OTP; 21 kiểm thử gateway và nhập bí mật đạt.
- Staging thật: API + SQL Server + Redis + SMTP thu thử đạt đăng nhập thường, quên/đổi mật khẩu, sai mã, giới hạn 5 lần, cooldown, hết hạn challenge/grant, mã cũ, dùng lại, ràng buộc tài khoản/mục đích/phiên và thu hồi JWT. Dùng 3 tài khoản giả lập riêng và vô hiệu chúng sau kiểm thử.
- Gmail UAT: cả hai luồng quên/đổi mật khẩu đạt qua API thật; Gmail chấp nhận 2 lượt gửi tới đúng địa chỉ đã duyệt. Phiên cũ trả 401 và đăng nhập bằng mật khẩu mới đạt. Tài khoản email UAT riêng đã vô hiệu sau kiểm thử.
- Gateway đã tắt gửi thật, trở về thu thử; ngân sách đã dùng 2/3, không tự gia hạn. Chủ hộp thư đã xác nhận nhận đủ 2 thư và nội dung rõ. Không truy cập hộp thư người nhận hoặc yêu cầu họ gửi lại OTP.
- Preview công khai trả 200 cho trang chính, manifest, service worker, icons và readiness qua API Staging.
- Trình duyệt trên Preview với API thật, không mock: Chromium desktop đạt cả hai luồng; WebKit mô phỏng iPhone/standalone đạt khi chạy lại trên phiên mới. Lượt WebKit đầu thất bại tại bước quên mật khẩu nhưng chưa giữ đủ thông tin an toàn để xác định nguyên nhân; chưa tái hiện lỗi UI. Không coi đây là kết quả không có lần chạy lỗi. Ba tài khoản riêng của kiểm thử trình duyệt đã vô hiệu sau thử nghiệm.
- Kiểm tra điều hướng WebKit bổ sung đạt 3/3 phiên mới: Safari, standalone sáng và standalone tối. Đăng nhập → Quên mật khẩu → quay lại đăng nhập không tràn ngang, không có lỗi trang và không gửi yêu cầu OTP. Lỗi ban đầu chưa tái hiện; không suy đoán nguyên nhân.
- CI lần đầu: 453 backend tests đạt, 2 kiểm thử còn giả định luồng reset cũ thất bại. Đã cập nhật kiểm thử tại `d868393`: endpoint xác nhận OTP quên mật khẩu công khai nhưng mã không hợp lệ vẫn bị chặn; kiểm thử audit không còn coi `reset_token=null` là bí mật dạng chuỗi. Không đổi mã ứng dụng.
- CI sau sửa kiểm thử đạt: 455 backend tests và 11 browser tests, không bỏ qua hoặc flaky trong bộ CI. Bằng chứng: https://github.com/TienDattttt/RiskDesk/actions/runs/48227010906. CI của bản bàn giao `775a9d6` cũng đạt 455 backend tests và 11 browser tests (0 lỗi, 0 bỏ qua, 0 flaky trong CI): https://github.com/TienDattttt/RiskDesk/actions/runs/48227871762.
- Đường dẫn hướng dẫn khôi phục trong cấu hình Staging đã chuyển sang Preview bàn giao. Đã gửi vào hộp thư thu thử và xác minh link đúng trang Quên mật khẩu, không có token. Gmail thật vẫn tắt và chỉ dùng 2/3 lượt gửi.

## Kiểm tra trên iPhone thật

1. Mở Preview bằng Safari; kiểm tra màn hình quên mật khẩu và ô OTP không tràn màn hình.
   Biểu tượng cài từ một Preview cũ vẫn mở link cũ; dùng link bàn giao mới để thử đúng phiên bản này.
2. Kiểm tra bàn phím số, dán mã, tự chuyển ô, xóa lùi, đếm ngược và gửi lại.
3. Thêm vào màn hình chính, mở bằng biểu tượng RiskDesk; kiểm tra cùng các màn hình trong cửa sổ ứng dụng.
   Đặc biệt thử mở Quên mật khẩu từ phiên mới và khi có lời nhắc cập nhật ứng dụng, do một lượt WebKit đầu chưa xác định được nguyên nhân thất bại.
4. Xác nhận hai email UAT có tên RiskDesk, tiếng Việt rõ và cảnh báo không chia sẻ mã. Không dùng lại mã của phiên UAT đã kết thúc.
5. Muốn thử gửi email thật thêm trên iPhone phải hẹn phiên UAT có giám sát; hiện hệ thống đã trở về thu thử. Không tự bật hoặc gia hạn vượt ngân sách đã duyệt.

## Quay lại và phát hành

Giữ image backend cũ `riskdesk-pwa-backend:a634e03`, cấu hình Staging trước OTP tại `.env.before-otp` và các Preview trước đó. Khi rollback, phối hợp frontend/backend tương thích; không sửa database Production và không khôi phục dữ liệu cũ đè lên dữ liệu đang sử dụng. Các liên kết đặt lại mật khẩu cũ không còn được API OTP chấp nhận.

OTP đã sẵn sàng nghiệm thu trên Staging; CI hồi quy và kiểm tra Preview đã hoàn tất. Chưa GO Production: còn nghiệm thu iPhone thật, làm rõ nếu tái hiện lượt WebKit đầu thất bại và các điều kiện phát hành trong `docs/production-release-plan-2026-12-09.md`. Việc tích hợp Production cần phê duyệt riêng.
