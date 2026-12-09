# Hoàn thiện giao diện RiskDesk —09/12/2026

Preview: https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app/

Mã frontend phát hành: `0de34d29ac8d3b27edf14fc45a6046c1fbe3be46`, nhánh `codex/mobile-pwa`. Mốc trước lượt sửa: `35a9372`; Preview đối chiếu `riskdesk-6ds7asdvn` vẫn được giữ.

## Trước / sau

| Trước | Sau | Màn hình |
|---|---|---|
| Chi tiết lỗi có thể chứa tên trường, thông báo phản hồi, mã yêu cầu | Lỗi tiếng Việt, nhãn trường dễ hiểu, hướng thử lại; chi tiết chẩn đoán được giữ trong đối tượng lỗi nội bộ | Thành phần tải/lỗi/thao tác dùng chung |
| Quên mật khẩu có liên kết thử nghiệm; nhắc token, byte/UTF-8, máy chủ | Không đưa liên kết thử nghiệm ra UI; hướng dẫn mở lại liên kết, kiểm tra email và nhập mật khẩu tự nhiên | Đăng nhập, đăng ký, kích hoạt, quên/đặt lại mật khẩu, tài khoản |
| Mã chỉ tiêu và tên role nội bộ; proxy/ML/YoY và nhãn thống kê khó hiểu | Tên chỉ tiêu tài chính; Thành viên/Quản trị viên; mô tả số liệu quá khứ, thay đổi năm trước và giải thích thuật ngữ | Tổng quan, thị trường, doanh nghiệp/hồ sơ, so sánh, sàng lọc, theo dõi/cảnh báo, dự báo, báo cáo |
| Lưu ý đơn vị Hoa Kỳ bị lặp; một số giới hạn trong nguồn là tiếng Anh | Gọn phần nhắc lặp, giữ lưu ý chính; đủ4 giới hạn nghiên cứu bằng tiếng Việt trong mục mở rộng | Dự báo phá sản Hoa Kỳ và biểu đồ kết quả/kiểm định |
| Trạng thái kỹ thuật và JSON thô trong quản trị | Nhãn trạng thái sử dụng/chạy thử, nhật ký có cấu trúc; vẫn phân biệt đúng chỉ tiêu/toán tử trước–sau | Mô hình, tài khoản, tác vụ, nhật ký quản trị |
| Lỗi dựng màn hình có thể làm mất giao diện | Thông báo chưa thể hiển thị, nút tải lại, nhắc nội dung chưa lưu; không hiện stack trace | Vùng bảo vệ lỗi hiển thị toàn ứng dụng |

Không thay thuật toán, ngưỡng, phép tính, đơn vị, schema/request, database, dữ liệu hoặc phân quyền. Các mã role cũ chỉ giữ nội bộ để tương thích tài khoản. Cảnh báo chưa hiệu chuẩn xác suất, phạm vi tài chính/Hoa Kỳ, đơn vị tiền tệ và giới hạn kiểm định vẫn có trên UI. Thông tin kiểm chứng mô hình/nhật ký vận hành cần thiết chỉ nằm trong khu Quản trị đã được kiểm soát quyền.

## Kiểm chứng

- 63 test frontend đạt, không bỏ qua; TypeScript/build và PWA gate đạt57 tài nguyên tĩnh.
- Review độc lập phát hiện mất tên chỉ tiêu trong audit lồng nhau; đã sửa ánh xạ tên/toán tử và khóa hàng ổn định, có test trước/sau bộ lọc.
- Kiểm thử request xác nhận method/body/header xác thực không thay đổi; test lỗi giữ status và chẩn đoán nội bộ, không biến thất bại thành thành công.
- [CI giao diện48148299911](https://github.com/TienDattttt/RiskDesk/actions/runs/48148299911) đạt cả matrix và tail:32 nhóm,266 lượt kiểm tra màn hình/trạng thái;0 lỗi trình duyệt và0 đường dẫn thiếu fixture. Ghim đúng URL/commit phát hành.

| Nhóm kiểm tra | Đã kiểm chứng |
|---|---|
| Người dùng |9 đường dẫn công khai/tài khoản/cài đặt và cổng đăng nhập; desktop1440px/iPhone393px, sáng/tối |
| Thành viên |16 mục và các thẻ hồ sơ doanh nghiệp, hai thẻ tài khoản; cả viewer/analyst, desktop/mobile sáng/tối; chặn trang quản trị |
| Quản trị viên |Mô hình/tác vụ, tài khoản, nhật ký; desktop/mobile sáng/tối |
| Trạng thái |Tải/trống/lỗi cho12 mục Thành viên và3 thẻ quản trị, desktop/mobile; không lộ thông tin lỗi giả lập |
| Biểu mẫu/kết quả |Mô phỏng dự báo Việt Nam/Hoa Kỳ, giải thích/biểu đồ;4 giới hạn nghiên cứu giữ đủ và dịch tiếng Việt; không ghi dữ liệu thật |
| Khôi phục |Cố ý đưa phản hồi sai cấu trúc: có thông báo chưa thể hiển thị và nút tải lại, không lộ stack trace |
| PWA |Manifest giữ nguyên; worker thực trên Chromium cache57 tài nguyên tĩnh, không cache API/ready; mở lại giao diện khi mất mạng |

- Các phiên/tác vụ có đăng nhập đều mô phỏng tại Playwright, không tạo/sửa dữ liệu thật. Tổng quan công khai lấy snapshot trực tiếp từ API Staging; metadata/giới hạn Hoa Kỳ dùng đúng artifact hiện có. Ảnh có dữ liệu mô phỏng là bằng chứng kiểm thử UI, không phải kết quả dự báo thực tế.

Ảnh và kết quả máy đọc được:
- Artifact `pwa-product-matrix-results`, `pwa-product-tail-results` trong CI trên; bản tải về tại `.superpowers/product-matrix-final/` và `.superpowers/product-tail-final/` (ignored). Tổng hợp: `.superpowers/product-results-final.json`.
- [Quên mật khẩu trước](../.superpowers/product-matrix-final/forgot-password-before.png) / [sau](../.superpowers/product-matrix-final/forgot-password-after.png).
- [Lỗi trước](../.superpowers/product-matrix-final/errors-before.png) / [sau](../.superpowers/product-matrix-final/errors-after.png). Đây là phản hồi lỗi được cố ý giả lập để kiểm tra việc loại thông tin kỹ thuật; không phải lỗi dữ liệu thật.
- [Giới hạn mô hình tiếng Việt](../.superpowers/product-tail-final/model-limits-after.png).

Nguồn chính: `frontend/src/lib/user-messages.ts`, `api.ts`, `format.ts`, `bankruptcy-input.ts`; `components/common.tsx`, `workspace-dialogs.tsx`, `ops/helpers.ts`, `screen-error-boundary.tsx`; các trang trong `frontend/src/pages/` và thành phần biểu đồ. Test: `frontend/tests/user-messages.test.mjs`, `deploy/staging/check_product_ui.mjs`.

## Phạm vi chưa thể nghiệm thu thay người dùng

- Safari/PWA trên iPhone thật: bàn phím, safe area, chữ lớn, chạm biểu đồ và cập nhật phiên bản. Mô phỏng WebKit không thay thiết bị thật.
- Email thật vẫn chưa nghiệm thu; Staging tiếp tục dùng hộp thư thử nghiệm theo lựa chọn đã xác nhận. Không thay SMTP trong lượt UI.
- [CI nghiệp vụ48148299915](https://github.com/TienDattttt/RiskDesk/actions/runs/48148299915) bị chặn trước khi chạy vì image SQL ghim sẵn không còn tải được (manifest unknown). Job frontend đạt. Không sửa backend/Docker ngoài phạm vi; không tuyên bố toàn bộ CI nghiệp vụ đạt.
- HTTPS backend thử nghiệm vẫn là tunnel tạm thời đã bàn giao; chưa phải cam kết vận hành lâu dài. Các giới hạn khoa học của mô hình không được xem là đã giải quyết bởi lượt sửa UI.

Main vẫn `5f45b2b`, checkout gốc sạch. Không merge/push main, deploy Production, hoặc sửa backend/cấu hình/dữ liệu/tài khoản Production. Dùng link Preview mới bằng Safari để thêm đúng phiên bản lên màn hình chính; link cũ là đường quay lại độc lập.
