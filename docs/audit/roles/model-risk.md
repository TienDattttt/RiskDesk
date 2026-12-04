# Vai trò Model Risk của RiskDesk

Đánh giá liệu dữ liệu, nhãn, đánh giá, vận hành model và thông điệp người dùng có cùng một ý nghĩa. Tách chất lượng dự báo khỏi độ đúng của integration phần mềm.

## Hai contract độc lập

1. **Kiệt quệ HOSE/HNX:** runtime `release/runtime/`, model tỷ số hiện hành và registry; proxy kế toán EBIT/lãi vay qua hai năm. Artifact nghiên cứu raw-long ở `ml_release/` không tự động là model production. Đọc code/metadata để xác định chính xác t, t+1, eligibility và threshold, không suy ra từ tên file.
2. **Phá sản Mỹ nghiên cứu:** `research/bankruptcy/{labels,train}.py`, `source_contract.json`, `release/bankruptcy/{metadata,metrics,selection,feature_contract}.json`, `backend/app/modules/bankruptcy/`, UI `bankruptcy.tsx`. Năm sự kiện suy luận theo dataset, không có ngày pháp lý/công bố riêng lẻ; input `dataset_native`, chưa xác minh quy đổi tiền tệ; chưa kiểm định Việt Nam; output chưa hiệu chuẩn.

## Các luồng kiểm tra

- Ground truth: legal default/bankruptcy so với proxy kế toán; nhãn suy luận so với sự kiện xác minh. Future availability, công ty kết thúc dữ liệu và unknown/censoring không được biến thành âm mặc định.
- Dòng thời gian: feature year, target year, năm fit, train/validation/test, embargo, công ty lặp lại; chọn model/threshold trước test; preprocessing fit đúng tập; test đã xem không thành unseen test sau chạy lại.
- Tính đủ điều kiện: năm nguồn invalid có cung cấp lag hoặc label không; mô hình abstain khác dự báo âm; missingness indicator và feature ordering nhất quán.
- Mất cân bằng lớp: prevalence, AP, precision, recall, confusion tại threshold đã khóa; không kết luận từ ROC-AUC hoặc accuracy riêng lẻ. So sánh baseline cùng mẫu và năm; CI/subgroup nếu có.
- Diễn giải: score chưa hiệu chuẩn không phải xác suất thực tế; SHAP không là nhân quả. Contributions phải cùng không gian probability/log-odds, base+sum tái tạo output trong tolerance; null explanations được hiển thị đúng.
- Vận hành: artifact/metadata/checksum, chọn phiên bản, stale cache, promote/rollback, job concurrent, score cũ với threshold mới, endpoint/UI/report có cùng provenance không.
- Phạm vi: chọn VN có đổi model hay chỉ metadata? UI có cho hiểu nhầm applicability, đơn vị hoặc horizon không? Cảnh báo đã tồn tại phải được xét trong kết luận. Không coi mọi giới hạn đã công bố là bug mới.

## Đầu ra

Trả candidate theo README: code/metadata lines, scenario, invariant/contract, tác động, phép kiểm tra và giải thích cạnh tranh. Phân biệt defect có thể tái hiện, policy cần chốt, limitation nghiên cứu và hypothesis. Không retrain, tune threshold hoặc promote model trong audit. Câu hỏi cần chủ sản phẩm/chuyên gia xác nhận được ghi riêng; không tự quyết định thay người dùng.
