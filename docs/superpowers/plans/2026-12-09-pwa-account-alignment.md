# Căn chỉnh tài khoản PWA

Nguồn đối chiếu: `http://localhost:50421/#account` và biểu mẫu hồ sơ của bản mẫu v4. Giữ hộp thoại và mọi handler hiện có; không chuyển sang trang mới hoặc thêm tính năng mẫu.

Nguyên nhân: quy tắc48px của mobile chỉ áp dụng input trong `.page`/`.login-shell`, không áp dụng dialog portal. Input tài khoản đo được37px trong khi nút hiện mật khẩu44px; quy tắc `.dialog-content` không trùng class thực tế. Hộp thoại chưa có căn chỉnh safe area riêng.

- [x] Chỉ thêm class nhận diện AccountDialog; CSS scoped dưới900px: trường48px, nút hiện mật khẩu44×48, tabs và nút đóng44px; đồng bộ khoảng cách, bo góc, chiều cao và cuộn safe area.
- [x] Build/test frontend; CI WebKit trước/sau ở320/393/430px, sáng/tối, chữ lớn, ngang/khung thấp. So sánh pixel desktop có đăng nhập của viewer/analyst/admin; kiểm thử biểu mẫu bằng mock, không ghi backend.
- [x] Deploy Preview nhánhcodex/mobile-pwa, kiểm tra manifest/SW, giữ nguyên main/Production; bàn giao ảnh và kết quả thật.

Kết quả:55 frontend tests, build/PWA gate và18 nhóm kiểm tra CI48133848203 đạt;12 cặp ảnh desktop trùng pixel. Preview6ds7asdvn, mã frontend2a2fc11. Chi tiết: `docs/pwa-account-ui-2026-12-09.md`.
