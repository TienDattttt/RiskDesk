# Gói nghiên cứu ML v2

`ml_release/` chứa hai artifact nhận bảng nguồn long-format theo [source contract](ml_release/source_contract.json) và [feature contract](ml_release/feature_contract.json).

| File | Phạm vi |
| --- | --- |
| `financial_distress_model.pkl` | Bản refit với nhãn đến năm tài chính 2025. |
| `financial_distress_evaluated.pkl` | Bản đã dùng trong đánh giá hồi cứu, fit với nhãn đến 2019. |

Dùng Python 3.11 và cài `pip install -r requirements-lock.txt`. Kiểm tra các file theo `ml_release/checksums.sha256` trước khi deserialise artifact tin cậy. Truyền bảng báo cáo đúng contract qua `model.predict(raw_long, source_contract=id, feature_year=t)`. Model đưa ra tín hiệu kế toán `accounting_bad_t` và xếp hạng có điều kiện cho hồ sơ đủ dữ liệu trong nhóm này. Xem đầy đủ mô tả bản chạy trong [metadata.json](ml_release/metadata.json).

API triển khai dùng bộ dự đoán tỷ số trong `release/runtime/`. Các notebook và artifact ML v2 phục vụ tái lập nghiên cứu về báo cáo nguồn.
