# Dự báo rủi ro phá sản trong RiskDesk

Chức năng nghiên cứu tại `#/bankruptcy` nhận một năm số liệu X1–X18 theo bộ dữ liệu Mỹ, dùng model riêng với mô hình kiệt quệ HOSE/HNX. Phiên bản hiện tại không nhận CSV, không tự lấy dữ liệu doanh nghiệp Việt Nam và không lưu lịch sử hồ sơ.

## Giới hạn sử dụng

Đơn vị tiền và quy đổi của dataset chưa được xác minh độc lập. Input contract là `dataset_native`: chỉ nhập số liệu có cùng thang đo với nguồn hoặc dùng nút Điền mẫu để kiểm tra. Không nhập số tiền VND/USD rồi hiểu rằng hệ thống tự đổi đơn vị. Màn hình hiển thị trạng thái nghiên cứu và cảnh báo này trước biểu mẫu.

Nhãn năm sự kiện được tái dựng từ năm cuối của công ty failed cộng một, được hỗ trợ bởi đối chiếu 20 năm với bảng bài báo. Không có ngày nộp đơn phá sản hoặc ngày công bố báo cáo để kiểm chứng từng trường hợp. Vì vậy đây không phải dự báo 12 tháng tính từ thời điểm nhập. Điểm 0–1 chưa hiệu chuẩn không phải xác suất thực tế. Nguồn và đối chiếu nằm trong `2026-11-30-event-feasibility-review.md`.

## Sử dụng

1. Đăng nhập RiskDesk, chọn Dự báo phá sản.
2. Chọn Điền mẫu để dùng hồ sơ nguồn nghiên cứu; bấm lần nữa để đổi mẫu. Mẫu không phải dữ liệu cập nhật của doanh nghiệp thật có định danh.
3. Nếu nhập tay: dùng dấu phẩy thập phân và dấu chấm nhóm nghìn, ví dụ 1.234,56. Nhập đủ 18 chỉ tiêu, giữ giá trị 0 và số âm khi phù hợp dữ liệu. X8 là vốn hóa thị trường.
4. Chọn Phân tích rủi ro. Đọc nhãn so với ngưỡng, thanh điểm và các yếu tố đóng góp. Bảng dưới biểu đồ cung cấp cùng thông tin bằng chữ.
5. Khi sửa hồ sơ, kết quả cũ được đánh dấu. Cần bấm dự báo lại để kết quả gắn với số liệu mới.

## Tái lập huấn luyện

Chạy trong môi trường Python 3.11 với dependencies backend (scikit-learn 1.7.2, pandas, joblib, SHAP, matplotlib). Từ root:

```powershell
docker run --rm -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MPLCONFIGDIR=/tmp/mpl -v F:\RiskDesk:/workspace -v F:\FinGuard\data:/input:ro -w /workspace riskdesk-backend:1.0.0 python -m research.bankruptcy.train --input /input/american_bankruptcy.csv --output /workspace/release/bankruptcy
```

Pipeline kiểm SHA256 nguồn trước khi học, xuất audit nhãn, split, tham số được chọn, metadata, metric, model, ví dụ, hình đánh giá và manifest checksum. Test chính không dùng target_year=2019. Các trường hợp thiếu năm theo dõi là unknown, không bị gán âm mặc định.

Train target 2000–2011; validation 2013–2014; test 2016–2018. CV mở rộng theo thời gian, không dùng company_name hoặc year làm feature. Công ty có thể tái xuất hiện qua các giai đoạn; kết quả công ty chưa thấy được báo riêng khi đủ lớp. Không refit model triển khai trên test rồi gắn metric cũ.

## API và vận hành

- `GET /api/v1/bankruptcy/model-info`: contract, mẫu và số liệu đánh giá.
- `POST /api/v1/bankruptcy/predict`: `features` đủ X1–X18, `input_unit: dataset_native`, `market: US|VN|other`, `report_year`, `display_name` tùy chọn.
- Cả viewer, analyst và admin đăng nhập đều sử dụng được. Audit ghi metadata request, không ghi 18 giá trị đầu vào.
- `BANKRUPTCY_RELEASE_PATH` mặc định `/app/release/bankruptcy` trong Docker. Model thiếu hoặc sai checksum chỉ khiến API phá sản trả 503; không thay production model của nghiệp vụ kiệt quệ.
- Artifact là file pickle/joblib tin cậy kèm manifest trong release, không tải model tùy ý của người dùng.

## Kiểm thử

Research unit/runtime tests chạy từ root với `PYTHONPATH` có backend:

```sh
python -m unittest research.bankruptcy.tests.test_labels research.bankruptcy.tests.test_runtime
```

Frontend: Node.js 24, `npm test` và `npm run build` trong frontend. E2E: `pwsh -File backend/tests/run-real-data-e2e.ps1 -BackendRegression` dùng stack và SQL Server riêng. Các lệnh chỉ được coi đạt khi có kết quả chạy, không dựa vào việc có test.
