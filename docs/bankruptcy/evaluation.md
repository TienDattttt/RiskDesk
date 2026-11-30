# Đánh giá mô hình phá sản nghiên cứu

Artifact: `bankruptcy-20261130T062009Z`, Random Forest. Số liệu lấy từ `release/bankruptcy/metrics.json`, không phải kết quả trên doanh nghiệp Việt Nam.

| Tập | Hồ sơ | Công ty | Nhãn dương | Năm mục tiêu |
| --- | ---: | ---: | ---: | --- |
| Train | 48.032 | 6.906 | 378 | 2000–2011 |
| Validation | 6.431 | 3.480 | 54 | 2013–2014 |
| Test | 8.627 | 3.294 | 83 | 2016–2018 |

Ngưỡng khóa từ validation: 0,05893188081035449. Tối ưu F2, hòa ưu tiên precision rồi ngưỡng lớn hơn. Không điều chỉnh sau xem test. Temporal CV AP: Logistic Regression 0,07463; HistGradientBoosting 0,09682; Random Forest 0,10419. Model phát hành là đúng estimator fit train đã đánh giá, không refit trên test.

| Chỉ số test | Giá trị |
| --- | ---: |
| AP | 0,22664 |
| ROC-AUC | 0,92922 |
| Precision | 0,16509 |
| Recall | 0,42169 |
| F1 | 0,23729 |
| F2 | 0,32169 |
| Brier | 0,00872 |
| TP / FP / FN / TN | 35 / 177 / 48 / 8.367 |
| F2 bootstrap 95% theo công ty | 0,24317–0,40245 |

Mô hình phát hiện 35 trong 83 mẫu dương và có 177 cảnh báo sai. ROC-AUC tốt không đồng nghĩa mọi cảnh báo đáng tin: precision tại ngưỡng này chỉ khoảng 16,5%. Baseline prior có AP 0,00962 và ROC-AUC 0,5.

Tập công ty chưa thấy có 1.299 hồ sơ nhưng chỉ 6 mẫu dương; phát hiện 1/6, precision 1/21. Không đủ cơ sở kết luận mạnh về khả năng tổng quát hóa cho công ty mới hoặc Việt Nam từ số mẫu này.

Đầu ra chưa hiệu chuẩn, chỉ gọi là điểm mô hình. Nhãn sự kiện là năm suy luận từ dataset, không có hồ sơ pháp lý riêng lẻ hoặc ngày công bố. Không phải point-in-time backtest hay chứng minh khả năng cảnh báo đủ 12 tháng. Đơn vị tiền tệ gốc chưa được xác minh; không quy đổi VND/USD.

## Nguồn và ghi công

Lombardo, G., Pellegrino, M., Adosoglou, G., Cagnoni, S., Pardalos, P. M., & Poggi, A. (2022). Machine Learning for Bankruptcy Prediction in the American Stock Market: Dataset and Benchmarks. Future Internet 14(8), 244. https://doi.org/10.3390/fi14080244 .

Repository tác giả: https://github.com/sowide/bankruptcy_dataset , công bố theo CC BY 4.0. Bản người dùng có hash và sai số làm tròn được đối chiếu trong `event-evidence-audit.json`. Không dựa riêng vào nhãn giấy phép của bản đăng lại Kaggle để bỏ ghi công nguồn tác giả.

## Checklist sửa báo cáo Word

- Bổ sung định nghĩa nhãn sự kiện suy luận và phạm vi kiểm chứng riêng với proxy EBIT/lãi vay.
- Mô tả đủ năm đầu vào, năm mục tiêu, khoảng cách tập và các hồ sơ unknown bị loại.
- Nêu hai mô hình độc lập: kiệt quệ HOSE/HNX và phá sản nghiên cứu trên dữ liệu Mỹ.
- Đưa bảng so sánh CV, kết quả test, PR/ROC/confusion và giới hạn precision/recall.
- Chụp màn hình nhập tay, thanh điểm có ngưỡng, SHAP và trạng thái kết quả cũ.
- Ghi rõ chưa xác minh đơn vị để dùng số tiền bất kỳ, chưa kiểm chứng Việt Nam và chưa dự báo pháp lý thực tế.
