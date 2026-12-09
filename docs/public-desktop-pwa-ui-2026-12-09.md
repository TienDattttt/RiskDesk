# Desktop công khai và sửa nhỏ PWA — 09/12/2026

Preview: https://riskdesk-ilybq19vy-pth-aimy04s-projects.vercel.app/

Mã frontend phát hành: `ac20b10a4571c8b39213a1c8a49c1de25eb1bd04`, nhánh `codex/mobile-pwa`. Bản đối chiếu trước sửa: Preview `riskdesk-m4mjzmc41` (`d7057d2`).

| Phạm vi | Thay đổi |
|---|---|
| Desktop chưa đăng nhập | Top navigation, giới thiệu ngắn, CTA đăng nhập/đăng ký; KPI thật, xu hướng/cơ cấu và phân bố rủi ro từ API công khai hiện có; giới thiệu công cụ dẫn tới cổng đăng nhập |
| Mobile | Chỉ căn kính lúp/placeholder, padding và chiều cao 48px của tìm kiếm/bộ lọc; áp dụng cả SearchDialog |
| Cài đặt | Dựa trên display-mode standalone hoặc navigator.standalone; tự cập nhật khi trạng thái thay đổi; không phụ thuộc tài khoản hay cờ cài đặt lưu trữ; hướng dẫn đúng trình duyệt |
| Cô lập | CSS desktop có tiền tố public và breakpoint từ900px; CSS tìm kiếm chỉ dưới900px; workspace desktop có đăng nhập giữ nguyên |
| Preview API | Rewrite không cache, chỉ trong output Vercel Preview, ghim đúng backend Staging hiện có. Không sửa backend hoặc CORS. Build Production bỏ qua cơ chế này |

Nguồn: `frontend/src/components/public-desktop.tsx`, `frontend/src/styles/public-desktop.css`, `frontend/src/components/mobile-shell.tsx`, `frontend/src/styles/mobile.css`, `frontend/src/pwa/{install-state,use-install-availability}.ts`, `deploy/staging/configure_preview_proxy.py`.

## Xác minh

- 55 kiểm thử frontend và2 kiểm thử cấu hình proxy đạt; TypeScript/build/PWA gate đạt.
- API thật qua Preview: tổng quan200, watchlists chưa xác thực401, Cache-Control no-store/private. Dữ liệu tổng quan629 doanh nghiệp có dự báo, không hardcode trong sản phẩm.
- Manifest standalone và icon/SW đúng MIME;57 tài nguyên precache HTTP200. Mã manifest/SW/icon không thay đổi trong lượt này.
- CI [48126455352](https://github.com/TienDattttt/RiskDesk/actions/runs/48126455352) đạt30 nhóm kiểm tra, không có lỗi trình duyệt:
  - WebKit: desktop công khai900/1024/1280/1440px sáng/tối; hai chế độ biểu đồ và cổng đăng nhập.
  - WebKit: so sánh ảnh trang Thêm desktop trước/sau, pixel trùng khớp cho viewer/analyst/admin × sáng/tối (6 cặp).
  - WebKit: tìm kiếm320/375/430px × sáng/tối; icon cách viền14px, lệch tâm0px, padding chữ44px; tìm kiếm, select và bộ lọc đều48px. SearchDialog căn đúng, không tràn ngang.
  - WebKit: khách/viewer/analyst/admin × Safari/standalone media/standalone navigator (12 tổ hợp); mục và hướng dẫn cài ẩn, không để hàng trống. Thử chuyển display mode trực tiếp và trình duyệt iOS không phù hợp đều đạt.
  - Chromium: worker thật hoạt động,57 tài nguyên tĩnh, mở lại giao diện khi ngoại tuyến; API/ready không vào cache. Bản Preview trước sửa câu đơn vị biểu đồ cũng đã đạt toàn bộ30 nhóm bằng WebKit trong CI48125784902.
- Các phiên Thành viên/Admin và danh sách rỗng trong ảnh tìm kiếm chỉ là fixture tại Playwright; không phải tài khoản/dữ liệu thật và không ghi database. Tổng quan dùng snapshot lấy trực tiếp từ API thật. Không tuyên bố đã kiểm thử mọi tác vụ nghiệp vụ trong lượt UI này.
- CI frontend và build đạt. Job integration tổng thể bị chặn trước khi chạy do image SQL ghim sẵn không còn tải được (`mcr.microsoft.com/mssql/server@sha256:4525e3…`, manifest unknown), CI48126454857. Không sửa Docker/backend ngoài phạm vi để xử lý việc này.
- Kiểm tra chỉ đọc: main vẫn `5f45b2b`, checkout gốc sạch; fingerprint6 container Production trùng baseline, readiness Production/Staging200. Không thay backend, quyền, thuật toán, dữ liệu hoặc tài khoản trong lượt này.

Ảnh desktop sáng/tối, tìm kiếm trước/sau và trang Thêm Safari/standalone cùng kết quả máy đọc được lưu trong artifact `pwa-browser-results` của CI; bản tải về nằm trong `.superpowers/public-ui-final/` (ignored).

## Xem trên iPhone

Mở Preview mới bằng Safari → Chia sẻ → Thêm vào màn hình chính → mở biểu tượng RiskDesk. Preview mới có origin riêng; biểu tượng của link cũ vẫn mở phiên bản cũ. Kiểm tra mục Thêm: Safari có hướng dẫn, bản mở từ biểu tượng không còn mục cài đặt; thử lại ô tìm kiếm khi bàn phím mở, chữ lớn và xoay màn hình.

WebKit mô phỏng không thay thế nghiệm thu trên iPhone thật. Backend vẫn dùng tunnel thử nghiệm miễn phí tạm thời và SMTP capture theo lựa chọn đã xác nhận. Các Preview trước vẫn giữ làm đường quay lại; không merge main hoặc promote/deploy Production.
