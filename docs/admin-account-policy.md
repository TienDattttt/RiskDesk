# Chính sách quản lý tài khoản

- Admin không tạo tài khoản qua giao diện hay API quản trị; người dùng tự đăng ký theo cấu hình hiện có.
- Trong quản lý người dùng, họ tên và email chỉ được xem, không sửa. API từ chối các trường này kể cả khi gửi kèm vai trò.
- Admin không tự hạ quyền, kể cả khi còn admin khác. Vẫn được quản lý vai trò tài khoản khác và khóa/mở tài khoản theo các ràng buộc hiện có.
- Giữ luồng tự sửa hồ sơ, OTP và kích hoạt lời mời đã tồn tại; không đổi schema/database.

Triển khai frontend và backend cùng commit sau CI và release gate. Thay đổi này không cần migration, init hoặc nhập lại dữ liệu.
