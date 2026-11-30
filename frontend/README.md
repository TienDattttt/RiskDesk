# RiskDesk

Màn hình `#/bankruptcy` nhận số liệu một năm theo contract dataset Mỹ và hiển thị thanh điểm/ngưỡng, yếu tố ảnh hưởng và bảng giải thích. Đây là bản nghiên cứu; chưa tự quy đổi VND/USD. Xem [hướng dẫn](../docs/bankruptcy/README.md).

RiskDesk hỗ trợ tra cứu, so sánh và theo dõi tài chính doanh nghiệp trên HOSE và HNX. Giao diện có chế độ sáng và tối. Dùng `Ctrl+B` hoặc `⌘B` để thu gọn điều hướng và `Ctrl+K` hoặc `⌘K` để tìm doanh nghiệp.

## Chạy cục bộ

Yêu cầu Node.js 22.12 trở lên và npm 11.5.1 trở lên.

```powershell
cd frontend
npm ci
npm run dev
```

Khởi động hệ thống và cổng API theo [hướng dẫn phát triển](../README.md#phát-triển-và-kiểm-thử), mở [RiskDesk](http://127.0.0.1:5173/) và đăng nhập bằng tài khoản đã được cấp. Các màn hình lấy dữ liệu từ API dự án. API xác định quyền theo vai trò `viewer`, `analyst` và `admin`.

Trong môi trường `development` và `test`, chọn **Đăng ký** trên màn hình đăng nhập để tạo tài khoản Người xem. RiskDesk mở trang đang truy cập ngay khi đăng ký thành công. Môi trường `staging` và `production` cấp tài khoản qua quản trị viên.

Trong lúc phát triển, Vite chuyển tiếp `/api`, `/health` và `/ready` đến `http://127.0.0.1:8000`. Có thể đổi đích qua `FIN_DISTRESS_API_TARGET` trong `.env.local`.

## Các luồng sử dụng

- **Tổng quan** chọn năm tài chính, xem xu hướng 5 hoặc 10 năm, kiểm tra biến động và xuất CSV.
- **Thị trường** xem độ phủ báo cáo, diễn biến rủi ro và danh sách doanh nghiệp theo sàn và năm. Altman Z″ có trong phần đối chiếu chỉ số tham chiếu.
- **Doanh nghiệp** chuyển giữa tổng quan, báo cáo tài chính, dự báo và đối chiếu cùng quy mô theo một năm tài chính. Chọn nhóm báo cáo và tải số liệu gốc VND dưới dạng CSV hoặc tải PDF dự báo của kỳ đang xem.
- **Sàng lọc** chọn năm và sàn, áp dụng bộ lọc nhanh hoặc nhập điều kiện theo phần trăm và số lần. Bộ lọc có thể lưu và xuất Excel. Chọn doanh nghiệp trực tiếp trên bảng để chuyển sang so sánh.
- **So sánh** đối chiếu tối đa bốn doanh nghiệp cùng năm qua báo cáo, tỷ số và dự báo. Đường dẫn lưu mã và năm đã chọn. CSV lưu số tiền theo VND.
- **Theo dõi, cảnh báo và báo cáo** quản lý danh sách cá nhân, quy tắc và hộp thư cảnh báo, tạo và tải PDF hoặc Excel theo quyền tài khoản.
- **Dự báo từ số liệu** nhận hai năm tài chính liền kề của doanh nghiệp phi tài chính. Điền số liệu báo cáo hoặc nhập mẫu CSV đã điền trong Excel. Có thể nhập tỷ số có sẵn bằng biểu mẫu hoặc JSON. Kết quả ghi năm dự báo, điểm, ngưỡng và tín hiệu EBIT so với chi phí lãi vay. Tài khoản Người xem cũng dùng được chức năng này.
- **Quản trị** quản lý tài khoản, nhật ký, phiên bản mô hình và tác vụ chấm điểm theo lô.

Biểu đồ hiển thị chi tiết khi rê chuột hoặc chọn điểm. Biểu đồ chuỗi thời gian hỗ trợ phím mũi tên và chạm để đọc từng kỳ. Các tương tác tôn trọng cài đặt giảm chuyển động của thiết bị. Xem cách nạp lại báo cáo và công thức Altman trong [tài liệu backend](../backend/README.md).

## Bản dựng và kiểm tra

```powershell
npm test
npm run build
npm run preview
```

Phục vụ nội dung `dist/` bằng máy chủ tệp tĩnh và chuyển tiếp `/api`, `/health`, `/ready` tới backend trên cùng origin. Nếu triển khai API trên origin riêng, đặt `VITE_API_URL` trước khi build và cấu hình `CORS_ORIGINS` của backend cho frontend. Chạy `npm run generate:api` khi OpenAPI ở cổng `8000` thay đổi để tái tạo kiểu TypeScript.

## Thành phần giao diện

- RiskDesk dùng khung Sidebar, Sheet, Breadcrumb và Tooltip cùng các thành phần Card, Table, Chart, Progress, Button, Badge, Input, Dialog, Separator và Skeleton từ [shadcn-fintech](https://github.com/abderrahimghazali/shadcn-fintech/tree/a905058c75a840896d27a16991f2e7cc1ca06f3f/src/components/ui). Bản sao MIT nằm trong `public/licenses/`.
- Theme dùng CSS variables và font Be Vietnam Pro cùng IBM Plex Mono. Refinitiv Element Framework cung cấp chỉ báo tải cho các màn hình nghiệp vụ.
