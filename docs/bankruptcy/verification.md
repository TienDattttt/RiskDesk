# Kiểm tra tính năng phá sản

## Các kiểm tra đã chạy

- Huấn luyện đủ ba thuật toán theo temporal CV, chọn ngưỡng validation, đánh giá test và kiểm serialize/reload: thành công; số liệu trong evaluation.md và release/bankruptcy/metrics.json.
- `python -m unittest discover -s research/bankruptcy/tests`: 9 test đạt, không bỏ qua sau khi artifact đã tạo. Bao gồm nhãn/censoring, split, payload, auth/503, checksum, API/offline parity và SHAP additivity.
- `npm test`: 16 test đạt, gồm parse số vi-VN và các test frontend hiện có.
- `npm run build`: TypeScript/Vite đạt. Có cảnh báo kích thước chunk hiện tại, không phải lỗi build.
- OpenAPI tái tạo bằng openapi-typescript; schema phá sản dùng tên riêng để không làm đổi tên Contribution của nghiệp vụ doanh nghiệp.
- Rà soát mã độc lập: đã sửa lỗi marker bị đẩy lệch thang đo gần 0/1. Lượt rà soát tiếp theo không tìm thấy lỗi cần sửa mới; manifest, metadata, threshold, metric và biểu đồ waterfall nhất quán.

## Giới hạn kiểm tra giao diện

Công cụ Computer Use dừng vì không xác định URL trình duyệt Windows đủ chắc chắn để thực thi chính sách. Không dùng phương thức điều khiển trình duyệt khác để vượt giới hạn. Chưa xác nhận trực quan desktop/mobile/sáng/tối bằng trình duyệt, chưa có ảnh chụp giao diện. Việc TypeScript build thành công và rà soát source không thay thế kiểm tra trực quan.

## Kiểm thử toàn stack

Sau khi build image, đã chạy `pwsh -File backend/tests/run-real-data-e2e.ps1 -BackendRegression -SkipBuild`: luồng HTTP toàn stack đạt, 9 research/runtime test đạt và **150 backend test đạt, không skip**, thời gian pytest 473,79 giây. Log cục bộ: `artifacts/bankruptcy-e2e-final.log`. Stack và database kiểm thử có tên riêng, tự dọn sau khi kết thúc.

Luồng HTTP xác nhận nhập snapshot thật, auth/CORS/readiness, hai endpoint phá sản, API/offline model behavior, tác vụ scoring, companies/portfolio/screening, watchlist, bốn loại alert, PDF/Excel, quyền download, retention và MLflow. Runtime test so sánh score và kiểm tra tổng SHAP.

Các lần đầu gặp timeout khởi động SQL Server/MLflow dưới tải Docker. Chỉ cấu hình kiểm thử được tăng thời gian warm-up; vẫn dùng readiness thật, không bỏ kiểm tra. Suite cũ có giả định chỉ deserialize một model; đã sửa để đếm riêng artifact kiệt quệ, và fixture cũ dùng đường dẫn model phá sản vắng mặt có chủ đích để không phụ thuộc release ngoài phạm vi test. Bản sửa đã nằm trong lượt 150 test đạt.

Live smoke qua HTTP trên app cục bộ cũng đạt: viewer nhận đúng model `bankruptcy-20261130T062009Z`, score khớp offline, trả đủ 18 đóng góp. Tài khoản viewer kiểm thử đã vô hiệu hóa; audit giữ để truy vết. Database/container phụ cho lượt kiểm tra riêng đã dọn. API và web cục bộ tại cổng 8080 healthy.

Đã kiểm riêng hàm chọn ngưỡng tối ưu bằng đếm vector hóa trên chính tập validation: tái tạo **đúng tuyệt đối** ngưỡng phát hành 0,05893188081035449, không thay model hoặc ngưỡng sau test.

Đã chuẩn hóa JSON release về LF và đặt trainer ghi LF trên mọi nền tảng. Kiểm tra SHA256 trên **cả sáu Git staged blob** đều khớp manifest, tránh việc Git đổi CRLF làm hỏng checksum khi clone. Kiểm tra tải, dự báo và giải thích trên bản release chuẩn hóa cũng đạt; model/threshold và nội dung số liệu không thay đổi.
