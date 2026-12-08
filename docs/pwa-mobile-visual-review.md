# Đối chiếu giao diện mobile RiskDesk — 09/12/2026

Nguồn thiết kế: bản trực quan v4 tại `localhost:50421`, đối chiếu trực tiếp tổng quan, tra cứu, tài khoản và Thêm. Mã mẫu nằm ở checkout gốc `.superpowers/brainstorm/mobile-preview/content/`; không đưa khung iPhone, công cụ duyệt, iframe hoặc dữ liệu DEMO vào ứng dụng.

**Preview mới:** https://riskdesk-m4mjzmc41-pth-aimy04s-projects.vercel.app/

**Commit giao diện:** `d7057d28bc13485e572994b957531c131fbace9d`, nhánh `codex/mobile-pwa`. Backend Staging giữ nguyên chính sách và mô hình đã kiểm toán.

| Phần | Thay đổi |
|---|---|
| Khung mobile | Header gọn, nền theo mẫu, điều hướng dưới 5 mục, safe area, vùng chạm và bố cục hẹp |
| Tổng quan | Thẻ xanh dùng số liệu thật, chỉ số hai cột, công cụ nhanh và danh sách đáng chú ý cho thành viên |
| Doanh nghiệp | Hàng mobile riêng dùng chung kết quả API/bộ lọc/phân trang; giữ năm, YoY, sparkline, so sánh và nhãn ngoài phạm vi |
| Tài khoản | Tách tiêu đề khỏi thẻ form; thống nhất input/nút cho đăng nhập, đăng ký, quên/đặt lại mật khẩu |
| Thêm | Nhóm công cụ có icon/mô tả, thẻ tài khoản thật, quyền admin riêng, đăng xuất và cài đặt |
| Biểu đồ và biểu mẫu khác | Tái sử dụng thành phần thật; chỉnh khoảng cách, tiêu đề, bảng cuộn và màu rủi ro sáng/tối |
| Luồng | Đặt lại vị trí cuộn sau Bắt đầu/chuyển trang khách; mở đúng khu vực quy tắc cảnh báo từ Thêm |

## Bằng chứng

- 50 kiểm thử frontend đạt; TypeScript/build/PWA gate đạt57 tài nguyên tĩnh.
- URL Preview công khai, manifest/icon/SW trả200 đúng MIME; bảo vệ toàn project Vercel giữ nguyên.
- Người dùng đã kiểm thử trên iPhone và xác nhận hài lòng với giao diện PWA. Kiểm thử hồi quy cho lượt desktop/sửa nhỏ tiếp theo được ghi riêng tại [báo cáo09/12](public-desktop-pwa-ui-2026-12-09.md).
- Không sửa backend nghiệp vụ, auth policy, thuật toán hoặc dữ liệu Production. Main vẫn `5f45b2b`, checkout gốc sạch. Sáu container Production giữ nguyên fingerprints và API ready200 sau cấu hình CORS Staging.

## Dùng thử và quay lại

Mở link mới bằng Safari. Nếu đã thêm một Preview cũ vào màn hình chính, thêm lại từ link mới để xem đúng bản này; các Preview có origin riêng. Tài khoản đã đăng ký trên Staging vẫn dùng được. SMTP vẫn là hộp thư thử nghiệm theo lựa chọn của người dùng.

Nghiệm thu trên iPhone thật còn cần kiểm tra: cài/mở standalone, safe area, bàn phím, chữ lớn, xoay màn hình, chạm biểu đồ và cập nhật PWA. Mô phỏng WebKit không thay thế kiểm tra thiết bị thật.

Mốc trước lượt sửa UI là `3630a89`; Preview ban đầu vẫn giữ tại https://riskdesk-7ybbeunza-pth-aimy04s-projects.vercel.app/. Không merge/push main, không deploy Production. Backend HTTPS thử nghiệm vẫn dùng tunnel miễn phí tạm thời như báo cáo Staging trước.
