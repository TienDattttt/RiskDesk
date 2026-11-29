# Triển khai dự báo từ dữ liệu doanh nghiệp

1. Kiểm thử API từ hai bộ số liệu tính tay. Dùng `POST /api/v1/inference/predict/statements` để kiểm tra năm liền kề, lệch cân đối, nhóm ngành, mẫu số bằng 0 và dữ liệu thiếu. Nối mô hình hiện hành qua `ScoringService`, công bố khả năng nhập báo cáo qua `model-info` và sinh lại kiểu OpenAPI cho frontend.
2. Kiểm thử nhập mẫu CSV từ Excel, năm đảo thứ tự, số 0 và ô trống, dấu thập phân, nhãn thiếu và lặp. Dựng hai chế độ trong trang `scoring.tsx`, hiển thị hai năm cùng mỗi dòng, tham chiếu đến nguồn BCTC, dự báo và tỷ số tính được. Giữ tương thích JSON tại chế độ tỷ số.
3. Chạy các bộ kiểm thử backend và frontend, build frontend và thử nhập hai bộ số liệu qua UI với mô hình đang sử dụng. Xác nhận điểm từ BCTC khớp điểm từ bộ tỷ số đã đối chiếu, thao tác nhập và sửa làm mất hiệu lực kết quả cũ.
