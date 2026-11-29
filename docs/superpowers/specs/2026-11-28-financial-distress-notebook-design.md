# Thiết kế refactor notebook financial distress

Ngày: 2026-11-28. Trạng thái: người dùng đã duyệt và yêu cầu triển khai, hiển thị rõ kết quả để chuyển Claude Code review.

**Cập nhật sau kiểm tra item-level:** Có `is_ebit` trực tiếp (9.200 bản ghi). Dùng chỉ tiêu này, không tái tạo EBIT từ PBT. `is_trong_do_chi_phi_lai_vay` có 7.958 giá trị âm, 1.039 bằng 0 và 12 dương trên 9.009 bản ghi; chi phí thông thường như giá vốn cũng chủ yếu được trình bày âm. Vì vậy chuẩn hóa expense = -reported_signed_expense với bản ghi <=0; 12 giá trị dương bất thường tạo unknown và được audit, không tự lấy abs. Giả định ban đầu PBT+interest và tương đương hai năm PBT âm đã được loại bỏ sau kiểm tra dữ liệu. Tiêu chí nhãn đã được người dùng chọn không đổi.

**Cập nhật sau review kế toán:** Kiểm chất lượng bảng cân đối bằng tổng tài sản so với tổng nguồn vốn công bố (`bs_tong_cong_nguon_von`), sai lệch >1% bị loại. Không dùng liabilities + reported equity làm điều kiện loại vì có báo cáo trình bày lợi ích thiểu số riêng. Lưu audit các thành phần và ghi rõ phạm vi equity nguồn. Năm không đạt schema/chất lượng không cấp feature lag nhưng vẫn có thể cung cấp EBIT/lãi vay hợp lệ để tạo nhãn.

## Mục tiêu và lựa chọn đã xác nhận

Refactor `e2e_fin_distress.ipynb` thành quy trình nghiên cứu ML chạy từ đầu đến cuối trên dữ liệu thật của thanhnp-uel. Người dùng chọn giữ toàn bộ mã trong một notebook; không tách module huấn luyện. Người dùng chọn nhãn đại diện: EBIT nhỏ hơn chi phí lãi vay trong hai năm liên tiếp.

Kết quả phải truy được phiên bản dữ liệu, công thức, quan sát bị loại, cách chia tập, lựa chọn mô hình/ngưỡng và kết quả chạy thật. Không nhập lại kết quả cũ, không tạo số liệu thay thế khi tải hoặc huấn luyện thất bại. Các assertion/kiểm thử tích hợp nằm trong notebook; dữ liệu cache và kết quả chạy là file đầu ra, không phải module mã nguồn.

## Hiện trạng đã kiểm tra

- Workspace chỉ có notebook 109 cell; không có Git repository hay AGENTS.md tại các cấp đường dẫn đã kiểm tra.
- Notebook đọc `final_data.csv` và `data_2022.csv` qua đường dẫn Google Drive; cả hai không có trong workspace. Không có mã tạo TARGET.
- Train/test chia ngẫu nhiên; scaler fit ngoài vòng CV; oversampling trước GridSearchCV; dò ngưỡng và nhiều cấu hình trực tiếp trên test; trọng số lớp cố định không có nguồn; biến bị tái sử dụng và nhãn báo cáo mô hình bị sao chép sai.
- Môi trường Python 3.11.9 chưa có pandas, scikit-learn, nbformat, nbclient. Có pyarrow. Sau duyệt sẽ tạo môi trường ảo riêng để cài và ghi lại phiên bản thực tế.

## Dữ liệu và bằng chứng

Nguồn tài chính: https://huggingface.co/datasets/thanhnp-uel/vietnam-listed-companies-financial-statements

Revision đã đọc: `a86d37d960c74890d39299d3e400802f832cc789`. Sáu file Parquet gồm balance_sheet, income_statement, cash_flow cho HNX và HSX. Đọc trực tiếp cả sáu file bằng pyarrow cho kết quả:

| Bảng | HNX: dòng / mã / năm | HSX: dòng / mã / năm |
| --- | --- | --- |
| balance_sheet | 525891 / 307 / 2009–2025 | 639959 / 386 / 2009–2025 |
| income_statement | 129527 / 307 / 2009–2025 | 162139 / 386 / 2009–2025 |
| cash_flow | 185447 / 307 / 2006–2025 | 236502 / 386 / 2008–2025 |

Tổng 1.879.465 dòng, 693 mã phân biệt. Không thấy khóa (ticker, year, item_code) trùng trong từng file và không thấy value null; điều này không có nghĩa mọi chỉ tiêu đều có cho mọi công ty/năm. Không ép kết quả về 646 mã hay 2000–2025. Mã sàn gốc là HSX; chỉ ghi chú đó là HOSE.

Tải theo revision cố định, timeout hữu hạn; kiểm SHA-256 theo fingerprint cùng revision; cache chỉ tái sử dụng sau xác minh. Lưu manifest đường dẫn, URL, checksum, thời điểm tải và phiên bản thư viện. Không âm thầm dùng main khi revision lỗi. Kiểm schema, miền năm, giá trị hữu hạn, khóa và mã sàn trước pivot. Không cộng/trung bình các bản ghi trùng.

Nguồn báo cáo: https://github.com/thanhnp-uel/vietnam-listed-companies-annual-reports

GitHub chứa README, từ điển và sample_index; PDF và chỉ mục đầy đủ được tác giả dẫn đến Zenodo DOI https://doi.org/10.5281/zenodo.20949551. Notebook kiểm tra metadata/chỉ mục có thể lấy được và báo độ phủ liên kết ticker/năm; phân biệt chỉ mục mẫu và chỉ mục đầy đủ. Chỉ mục mẫu không được trình bày là kiểm chứng toàn bộ số liệu. Không tải toàn bộ kho PDF hoặc thêm OCR/NLP ngoài phạm vi refactor mô hình tài chính. Nếu không tiếp cận được Zenodo, ghi lỗi và giới hạn đối chiếu; không giả PDF hay thông tin kiểm toán.

Dataset không có nhãn vỡ nợ, ngày công bố, lịch sử sửa đổi BCTC, ngành được xác minh hay giá thị trường. Không chế tạo các trường này. Đây là nghiên cứu hồi cứu theo năm tài chính, không khẳng định là backtest point-in-time hoặc dự báo vỡ nợ thực tế.

## Định nghĩa nhãn và thời gian

Với năm đích s:

`bad_s = EBIT_s < interest_expense_s`

`distress_s = bad_(s-1) AND bad_s`, với s-1 và s phải là hai năm lịch liên tiếp của cùng công ty.

Mỗi quan sát dùng đặc trưng BCTC năm t và lịch sử tối đa t-1 để dự báo `distress_(t+1)`. Ghép năm chính xác bằng khóa công ty và năm; không dùng shift theo hàng nếu có khoảng trống. Sàn là thuộc tính nguồn; kiểm tra một ticker có xuất hiện trên hai sàn hay không và dừng nếu khóa công ty/năm mơ hồ.

Dùng EBIT trực tiếp từ `is_ebit` và chuẩn hóa chi phí lãi vay từ `is_trong_do_chi_phi_lai_vay`. Không dựng EBIT bằng PBT+interest; hiển thị bảng chênh lệch giữa EBIT nguồn và công thức này để thấy sự khác biệt. Không gọi nhãn là hai năm PBT âm hoặc bằng chứng vỡ nợ. Không lấy chi phí tài chính tổng hay lãi vay trên cash-flow thay chi phí lãi vay income-statement; không thay missing bằng 0 để tạo nhãn; không dùng abs để xóa ngoại lệ dấu.

Thiếu một trong các năm/chỉ tiêu bắt buộc: nhãn unknown, không gán healthy. Chi phí bằng 0 vẫn áp dụng bất đẳng thức đã chọn (không chia cho 0). Giá trị nguồn <=0 được đổi dấu thành expense >=0 theo quy ước biểu diễn signed expense đã kiểm tra; giá trị nguồn dương bất thường bị loại khỏi tạo nhãn và xuất audit riêng.

Mẫu chính giới hạn các quan sát có cấu trúc BCTC doanh nghiệp thông thường và đủ chỉ tiêu bắt buộc. Ngân hàng/chứng khoán/bảo hiểm có mẫu biểu khác được nhận diện bằng chỉ tiêu đặc thù đã có thật và ghi rõ lý do loại. Không tuyên bố đã phân loại ngành toàn bộ chính xác khi thiếu metadata ngành độc lập. Lập bảng độ phủ trước/sau từng bộ lọc và danh sách bị loại để kiểm tra.

Nhãn này phụ thuộc một phần vào bad_t đã biết tại thời điểm dùng BCTC năm t. Vì vậy phải có baseline `predict bad_t` bên cạnh DummyClassifier để thấy mô hình có cải thiện so với trạng thái kế toán năm trước hay không. Không mô tả bài toán là dự báo lần đầu rơi vào distress.

## Đặc trưng

Lập bảng mapping tường minh từ item_code/item_name thực tế cho từng schema/sàn; in mức độ phủ, xung đột và nguồn. Không fuzzy-match rồi tự chọn chỉ tiêu. Ưu tiên tỷ số không phụ thuộc đơn vị: nợ/tổng tài sản, vốn chủ/tổng tài sản, thanh khoản hiện hành/nhanh, doanh thu/tài sản, lợi nhuận/doanh thu, EBIT/tài sản và CFO/nợ nếu chỉ tiêu có thật và tương thích.

Không dùng PB vì không có giá thị trường. Không tự thay tổng nợ vay bằng nợ phải trả mà vẫn gọi cùng tên. Mẫu số không hợp lệ hoặc bằng 0 tạo missing kèm thống kê; không tạo inf. Chỉ tính thay đổi/lag từ năm liền trước thật sự. Không dùng TARGET, năm đích, ticker hay source identifiers làm predictor. Danh sách predictor khai báo tường minh.

Các lựa chọn mapping/công thức, ngưỡng chất lượng tối thiểu và mô hình cụ thể thuộc người triển khai, nhưng phải công khai trước chạy test. Không lựa chọn feature theo tương quan trên test.

## Chia tập và chọn mô hình

Phương án mặc định theo năm đích, sẽ dừng để báo nếu độ phủ/lớp không đủ:

- Train: năm đích <= 2019.
- Validation chọn ngưỡng: năm đích 2021–2022.
- Test khóa: năm đích 2024–2025.
- Năm đích 2020 và 2023 không tham gia đánh giá/fit: khoảng cách bảo thủ để nhãn của tập trước xảy ra trước năm đặc trưng đầu tiên của tập sau.

Kiểm `max(train.label_year) < min(validation.feature_year)` và tương tự validation/test. CV expanding-window theo khối năm đích trong train, giữ toàn bộ công ty của một năm cùng fold, và purge để nhãn train trước năm đặc trưng validation. Không áp dụng TimeSeriesSplit trực tiếp lên hàng panel hoặc CV ngẫu nhiên. Kiểm đủ hai lớp trong từng fold; lỗi thì dừng thay vì tạo kết quả đẹp.

Doanh nghiệp có thể lặp qua các năm giữa các tập: mục tiêu là dự báo tương lai cho quần thể niêm yết trong snapshot. Không khẳng định tổng quát hóa sang doanh nghiệp chưa từng thấy. Báo khả năng survivorship bias vì chưa có lịch sử universe/hủy niêm yết được xác minh.

EDA về missingness và phân bố đặc trưng phục vụ thiết kế dùng train. Các bảng độ phủ dữ liệu là audit cấu trúc, không dùng để chọn mô hình theo kết quả test.

Pipeline chứa imputation, scaling khi cần và estimator, fit riêng từng fold. Không oversampling ngoài fold; ưu tiên class_weight balanced tính từ train mỗi fold và đối chiếu cấu hình không trọng số. Baseline cùng các ứng viên gọn: logistic regression, decision tree, random forest, histogram gradient boosting nếu phiên bản hỗ trợ phù hợp. Không giữ stacking CV ngẫu nhiên hay grid rất lớn từ notebook cũ chỉ để có nhiều mô hình.

Chọn mô hình/hyperparameters theo mean average precision trên CV train; báo các fold và số mẫu/lớp. AP phải gọi đúng tên, không đánh đồng với diện tích hình thang PR-AUC. Fit ứng viên được chọn trên train, chọn threshold tối đa F2 chỉ trên validation (ưu tiên recall là lựa chọn của người triển khai phù hợp bài toán; không giả chi phí kinh tế). Cố định mô hình và threshold trước mở test; không refit trên validation rồi giữ ngưỡng mà chưa có thiết kế hiệu chỉnh mới.

Test một lần cho mô hình đã chọn và các baseline đã định trước. Xuất AP, ROC-AUC từ scores, precision, recall, F1/F2, balanced accuracy, MCC, confusion matrix [0,1], số mẫu, tỷ lệ lớp và kết quả từng năm. Accuracy chỉ phụ trợ. So sánh ngưỡng 0.5 và ngưỡng validation như hai cấu hình được định trước, không dùng test để chọn lại. Kiểm probability/score đúng cột lớp 1. Không gọi score đã dùng class weighting là xác suất vỡ nợ đã được calibration.

## Notebook và đầu ra

Các phần: mục tiêu/nguồn/giới hạn; môi trường và config; tải và audit; mapping; panel/nhãn; chia tập và kiểm tra leakage; EDA train; pipeline/CV; khóa mô hình/ngưỡng; test; giải thích mô hình; lưu và tái nạp artifact.

Mọi hàm nằm trong notebook, giữ DataFrame gốc bất biến và tên biến rõ. Không tắt toàn bộ warning. Giải thích bằng coefficient/importance phù hợp mô hình, chỉ trên train hoặc validation; không dùng test để chọn feature. Không bắt buộc SHAP hoặc thêm thư viện chỉ để trình diễn.

Backup notebook gốc nguyên byte trước sửa. Notebook mới không giữ outputs cũ. Chạy notebook bằng kernel sạch với bộ dữ liệu thật và lưu outputs phát sinh; kết quả CSV/JSON, manifest, mapping, audit mẫu loại, dự đoán test và artifact pipeline/ngưỡng/danh sách feature vào thư mục kết quả riêng. Tái nạp artifact và đối chiếu predictions để kiểm tra preprocessing/inference nhất quán. Mô hình xuất tương ứng phạm vi train đã báo, không tự gọi là mô hình triển khai mới nhất. Nếu thêm dự đoán năm 2026 thì ghi rõ chưa có nhãn đánh giá và không dùng làm bằng chứng chất lượng.

## Kiểm chứng chấp nhận

1. Kiểm tra notebook hợp lệ; compile các cell code.
2. Kiểm thử tích hợp cho khóa trùng, năm bị hổng, missing label, ranh giới hai năm, mẫu số 0, không đưa future feature vào X, temporal folds và pipeline fit. Dữ liệu nhỏ chỉ là ca kiểm thử logic, tuyệt đối không dùng train/báo kết quả nghiên cứu.
3. Tải đủ 6 Parquet và xác nhận checksum, đếm lại độ phủ thực tế.
4. Chạy toàn bộ notebook từ kernel sạch, không lỗi; ghi rõ cell nào không thể chạy và nguyên nhân nếu nguồn ngoài không truy cập được.
5. Kiểm metrics tính từ predictions đã lưu; các baseline dùng cùng test rows. Kiểm không có chọn mô hình/ngưỡng từ test.
6. Tái nạp artifact cho cùng predictions; ghi lại dependencies thực tế để tái lập.
7. Review độc lập quy trình nhãn/thời gian/leakage và kết quả thực thi trước thông báo hoàn tất.

Không cam kết một mức accuracy hay ưu thế trước khi đo. Nếu proxy hoặc baseline cho thấy ML không cải thiện thì báo nguyên kết quả.

## Phương án đã cân nhắc

- Notebook + module Python: dễ kiểm thử và tái sử dụng; người dùng không chọn vì muốn giữ mã trong một notebook.
- Một notebook với hàm rõ ràng và kiểm thử tích hợp: phương án người dùng chọn; phải kiểm tra bằng kernel sạch để giảm phụ thuộc thứ tự cell.
- Hệ thống MLOps/OCR/NLP đầy đủ: vượt phạm vi refactor notebook và chưa có yêu cầu/nhãn phù hợp.

## Tài liệu đối chiếu

- Dữ liệu và provenance: hai nguồn gốc của người dùng, metadata/fingerprint cùng revision Hugging Face.
- https://scikit-learn.org/stable/common_pitfalls.html — split trước fit preprocessing; pipeline trong CV; test không tham gia lựa chọn.
- https://scikit-learn.org/stable/modules/cross_validation.html — CV dữ liệu có thứ tự thời gian.
- https://scikit-learn.org/stable/modules/classification_threshold.html — chọn ngưỡng trên dữ liệu tách khỏi fit và test.
- https://scikit-learn.org/stable/auto_examples/model_selection/plot_precision_recall.html — precision/recall và AP cho mất cân bằng; AP khác trapezoidal PR area.
- https://www.atlantis-press.com/article/125997542.pdf — nghiên cứu dự báo distress tại Việt Nam với tiêu chí EBIT thấp hơn chi phí lãi vay hai năm liên tiếp; không nhận là đã tái lập toàn bộ nghiên cứu.

Thiết kế chỉ được triển khai sau khi người dùng duyệt theo skill brainstorming của Superpowers đã được yêu cầu.
