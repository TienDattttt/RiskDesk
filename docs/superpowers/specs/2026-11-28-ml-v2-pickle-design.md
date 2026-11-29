# ML v2: sửa các finding và artifact .pkl độc lập notebook

Người dùng đã yêu cầu sửa hoàn chỉnh tầng ML sau khi nhận chẩn đoán 7 finding; không sửa backend. Giữ toàn bộ implementation ML trong notebook như lựa chọn trước. Các ca test và script chạy/kiểm tra là tooling; không tạo module runtime bắt buộc cho model.

## Phương án thực hiện trong phạm vi đã ủy quyền

Chỉ đổi đuôi joblib không khắc phục hợp đồng suy luận. Tạo module runtime ngoài notebook đi ngược lựa chọn giữ mã trong notebook. Phương án dùng: class suy luận định nghĩa trong notebook, serialize bằng cloudpickle vào .pkl thực; nạp bằng pickle.load trong tiến trình/thư mục khác để xác nhận không cần mã notebook hoặc module tự viết bên ngoài. cloudpickle và các thư viện số là dependencies có lock.

## Dữ liệu/định nghĩa cố định

- Giữ HF revision a86d37d960c74890d39299d3e400802f832cc789, toàn bộ 6 checksum; GitHub/Zenodo metadata được audit như trước.
- EBIT là is_ebit; lãi vay là is_trong_do_chi_phi_lai_vay, expense=-signed khi <=0; dấu dương unknown. Không thay bằng PBT+interest.
- Nợ là liabilities; reported equity có thể chưa gồm minority. Balance gap dùng assets so published financing, <=1%; minimum current feature fraction=.75.
- 12 tỷ số cơ sở + lag năm t-1 chính xác; thêm interest_to_assets-ebit_to_assets và lag của nó, tổng 26 feature có công thức minh bạch. Năm không đạt chất lượng không cấp predictor lag; EBIT/lãi vay đủ bằng chứng vẫn dùng cho label.
- Proxy target_s = bad_(s-1) AND bad_s. bad_t=0 cho quyết định proxy âm chắc chắn, không suy ra doanh nghiệp an toàn theo mọi nghĩa.
- Source contract nhận đúng long-format 9 trường của snapshot, có item_code và source_file/source_sheet, mã sàn. Contract ID và mapping/dấu/giới hạn unit đi cùng artifact; chưa xác minh currency/unit gốc nên không tự gán VND. Chỉ hỗ trợ profile nguồn đã khóa; nguồn khác phải được đối soát, không chỉ đổi tên EBIT.
- Sau review: kiểm thêm tên chỉ tiêu canonical từ snapshot theo statement+item_code; từ chối cột ngoài hợp đồng (gồm currency/unit khai báo khác). Đây là kiểm mâu thuẫn định danh, không phải xác thực được một giá trị số bị cố ý giả mạo nhưng vẫn mang tên đúng. Label evidence theo schema thu nhập được tách khỏi completeness của predictor balance. Toàn bộ lag chỉ nhận năm scoring_eligible, bao gồm EBIT/lãi vay hợp lệ.

## Đầu vào/suy luận

Public API duy nhất `predict(raw_long, *, source_contract, feature_year=None) -> DataFrame` tự kiểm tra, pivot/mapping, tạo ratios/lag, gate và chấm điểm. Không xuất public pipeline cho người dùng gọi predict mặc định. Raw thiếu cột/giá trị khóa, duplicate/conflict hoặc inf bị từ chối rõ ràng; dữ liệu công ty thiếu chỉ tiêu -> insufficient_data; schema tài chính -> unsupported_schema; contract không khớp -> unsupported_source_contract. Không trả alert=False cho hồ sơ không thể đánh giá. Missing t-1 có thể impute theo training; EBIT/lãi vay hiện tại phải hợp lệ.

Lỗi định danh/provenance/malformed structure làm abstain nguyên batch; thiếu chỉ tiêu từng công ty xử lý từng hồ sơ. Với feature_year cụ thể, phạm vi batch là mã xuất hiện ở năm t hoặc t-1; mã chỉ có t-1 được giữ và báo missing current-year. Single named stale request giữ identity. Cần gọi riêng hồ sơ có nguồn lỗi nếu muốn các batch còn lại vẫn chạy; metadata public là defensive copy.

Output: ticker, exchange, feature_year, target_year, data_status, reason, current_bad, ranking_score, ranking_score_kind, continuation_score (ML uncalibrated), alert, model_version, trained_until_label_year, calibrated=False. Unknown có score missing, alert missing. bad_t=0 có score=0 và alert=False theo proxy; bad_t=1 có alert=True, ML dùng xếp ưu tiên. Chính sách này được chọn trước lần chạy v2 dựa trên yêu cầu sửa và phân tích trước, không chọn lại sau test mới.

## Chọn và đánh giá ML

Tách scoring eligibility (không cần tương lai) khỏi label/training eligibility. Tạo feature chưa có nhãn test; chỉ materialize nhãn train/validation trước lock. Chỉ sau lock mới tạo, thống kê và export nhãn test. Ghi retrospective_previously_seen_test=True; không tuyên bố có dữ liệu tương lai chưa từng xem.

Trước lock, chỉ transform panel tới fiscal2022, không export current_bad hoặc transformed annual states fiscal2023–2025 vì có thể suy ra nhãn test bằng self-join. Audit raw checksum/độ phủ toàn snapshot vẫn được phép; full panel và scoring exports sinh sau lock. Danh sách prelock CSV được kiểm giới hạn năm, lưu hash và min/max year làm bằng chứng. Validation xuất đủ precision/recall/F2/counts cho policy kế toán và diagnostic model cutoff.

Giữ train target<=2019, validation 2021–2022, test 2024–2025, embargo 2020/2023. CV expanding/purge tại target years 2015/2017/2019. Fit/select ranker trong nhóm bad_t=1, target là bad_(t+1) tương đương proxy trong nhóm này. Cần đủ 2 lớp mỗi fold. Pipeline imputation/scaling nằm trong fold.

Baseline cùng vòng CV: constant conditional prior, accounting gap (interest-EBIT)/assets. ML: regularized logistic (C=.01,.1,1,10; class_weight None/balanced), tree depth2/4 leaves5/15, RF200 trees depth4/None leaves5/15, histogram boosting150 iterations leaves7/15 learning_rate .05/.1; early_stopping=False. mean conditional CV AP chọn winner trên tất cả candidate; tie dùng thứ tự khai báo đơn giản trước. Đồng thời lưu best learned candidate và continuation_score nếu baseline thắng; không ép model phức tạp phải thắng.

Validation: báo conditional AP/AUC và so sánh policy kế toán với gated-score threshold tối đa F2 (tie highest). Threshold ML là benchmark diagnostic, không phải alert policy mặc định của file latest refit. Khóa candidate/parameters và chính sách trước test. Test: conditional/full metrics, PR/ROC, confusion, per-year, top-K với các K cố định 25/50/100 mỗi năm (cắt theo số quan sát); paired ticker bootstrap 2000 lần seed42 cho F2 difference, không dùng CI để retune. Báo cả ngưỡng diagnostic với đúng provenance.

## Hai artifact có provenance riêng

1. `financial_distress_evaluated.pkl`: ranker train target<=2019, đúng model đã dùng trong evaluation v2; alert=bad_t; benchmark ML threshold đã chọn validation được lưu dưới diagnostic metadata, không áp lên bản refit.
2. `financial_distress_model.pkl`: cùng candidate/hyperparameters đã khóa, refit ranker và best learned model trên mọi label-known quality-eligible bad_t=1 với target<=2025; alert vẫn bad_t và không mang threshold score của bản fit cũ. Chưa có prospective test cho bản latest này; training cutoff và trạng thái không calibration phải hiện trong output. Chấm current2025 -> target2026 trên raw có sẵn; không tạo nhãn2026 giả.

Nếu baseline gap thắng, dùng gap cho ranking_score, vẫn xuất continuation_score của best learned estimator đã train để nghiên cứu; giải thích rõ hai score. Không chuyển score thành phần trăm phá sản.

## Kiểm chứng và giao

Backup notebook v1 nguyên byte. RED→GREEN cho artifact default-call contract, all-missing, missing EBIT/interest/sign, bad_t0, missing lag, balance minority, actual bad quality lag, duplicate/cross-exchange, contract mismatch, future invariance, scoring2025 withoutlabel, temporal folds, label masking and serialization. Tất cả ca nhỏ là fixtures logic, không dùng để training/report quality.

Hiển thị bảng lỗi nguồn/mẫu loại/missingness nguyên nhân tử-mẫu (kể cả zero/negative denominator), schema mapping, feature contract, folds, CV, validation, test, CI/top-K, lịch sử refit và scoring2026 trong notebook. Fresh-process pickle.load từ thư mục trống, không import notebook/module tự viết: raw->26feature->score->alert khớp cho bản evaluated, latest và cả edge cases. Kiểm artifacts/checksum và giữ review cũ. Một reviewer độc lập kiểm toàn bộ thay đổi trước bàn giao. Không chạm hai repository backend.
