# Căn chỉnh tài khoản PWA —09/12/2026

Preview: https://riskdesk-6ds7asdvn-pth-aimy04s-projects.vercel.app/

Frontend phát hành `2a2fc110ad5d9f36bef46a90c4a39eaa3e3570ea`, nhánh `codex/mobile-pwa`. Vào **Đăng nhập → Thêm → Tài khoản & giao diện** hoặc chạm thẻ tài khoản.

Đã đối chiếu trực tiếp `http://localhost:50421/#account` và biểu mẫu hồ sơ của bản trực quan v4. Giữ hộp thoại, nội dung và luồng PWA hiện tại; chỉ căn chỉnh trên mobile. Không thêm các nút mô phỏng hoặc trang tài khoản mới.

| Thay đổi | Phạm vi |
|---|---|
| Input37→48px; khoảng cách nhãn/trường và bo góc đồng nhất | Hồ sơ và đổi mật khẩu |
| Nút hiện mật khẩu44×48px, căn giữa với input; nút đóng44px | Riêng hộp thoại tài khoản |
| Tabs chia đều, nút lưu dễ chạm; nội dung dài xuống dòng và form cuộn trong vùng khả dụng | Dưới900px, light/dark, có tính safe area |

Mã sản phẩm chỉ đổi1 class tại `frontend/src/components/workspace-dialogs.tsx:534` và thêm CSS `.account-dialog` dưới breakpoint900px tại `frontend/src/styles/mobile.css`. Không sửa handler/state, API client, backend, phân quyền, database, dữ liệu, thuật toán, manifest, worker hoặc icon. Không thay các hộp thoại/màn hình khác.

## Kết quả đã xác minh

- 55 kiểm thử frontend đạt; TypeScript/build/PWA gate đạt.
- [CI account UI48133848203](https://github.com/TienDattttt/RiskDesk/actions/runs/48133848203) đạt18 nhóm kiểm tra,0 lỗi trình duyệt.
- WebKit:320/393/430px × sáng/tối; cả hai biểu mẫu có input48px, font16px, nút hiện mật khẩu căn giữa; email/vai trò vẫn chỉ đọc.
- Desktop1440px:12 cặp ảnh hồ sơ/đổi mật khẩu trước/sau trùng pixel, cho viewer/analyst/admin × sáng/tối.
- Tên/email dài, chữ20px, khung393×360 và ngang852×393: không tràn hộp thoại, cuộn tới nút cuối được. Bài kiểm thử chờ WebKit cập nhật viewport units trước khi đo.
- Mock hoàn toàn tại Playwright: lưu tên vẫn chỉ PATCH full_name; xác nhận mật khẩu sai không gửi request; lỗi mật khẩu hiện tại được hiển thị; đổi thành công đăng xuất và yêu cầu đăng nhập lại. **Không có thao tác ghi tài khoản/database thật.**
- Chromium: manifest trước/sau giống nhau; worker thực hoạt động,57 tài nguyên tĩnh, không cache API/ready, mở lại được giao diện khi ngoại tuyến. Publish gate xác minh đúng Preview/commit và MIME icon/manifest/SW.
- Main vẫn `5f45b2b`, checkout gốc sạch. Không thao tác Production hoặc sửa cấu hình/backend Staging; giữ SMTP capture và cơ chế Preview hiện có. Không kiểm toán lại nghiệp vụ/backend ngoài phạm vi UI.

Ảnh trước/sau sáng/tối và `results.json`: artifact `pwa-account-results` của CI, bản tải về tại `.superpowers/account-ui-final/` (ignored). Tài khoản/tên/email trong ảnh là fixture kiểm thử, không phải dữ liệu người dùng thật.

## Kiểm tra trên iPhone thật và quay lại

Mở link mới bằng Safari, đăng nhập Staging, vào Thêm và mở tài khoản. Kiểm tra bàn phím, safe area trong standalone và cỡ chữ hệ thống. WebKit mô phỏng/khung thấp không thay cho kiểm tra bàn phím iPhone thật. Muốn cài đúng bản mới, thêm link Preview mới vào màn hình chính; biểu tượng của link trước vẫn mở bản trước.

Preview trước sửa vẫn giữ tại https://riskdesk-ilybq19vy-pth-aimy04s-projects.vercel.app/ và mốc mã trước sửa là `a8dae94`. Có thể quay lại phiên bản đó riêng trên nhánh PWA. Không merge main hoặc promote/deploy Production. Backend vẫn dùng tunnel Staging miễn phí tạm thời đã bàn giao trước đó.
