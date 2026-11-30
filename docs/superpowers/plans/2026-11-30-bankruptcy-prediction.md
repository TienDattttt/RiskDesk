# Bankruptcy Prediction Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Do not start product implementation until the user reviews this proposal.

**Goal:** Thêm màn hình dự báo rủi ro phá sản riêng cho RiskDesk từ dữ liệu người dùng cung cấp, với nhãn, phạm vi kiểm chứng và điểm mô hình được trình bày trung thực.

**Architecture:** Một pipeline huấn luyện offline xuất artifact và contract riêng. FastAPI nạp artifact phá sản độc lập với registry kiệt quệ hiện tại; React cung cấp nhập một hồ sơ hoặc CSV nhiều hồ sơ. Không tự chấm doanh nghiệp HOSE/HNX bằng model Mỹ.

**Tech Stack:** Python 3.11, pandas, scikit-learn 1.7.2, joblib, SHAP, FastAPI, Pydantic, React, TypeScript, Vite, Recharts; tận dụng dependencies đang có.

**Spec:** Phần “Thiết kế đề xuất” trong chính tài liệu này là đặc tả dự thảo để người dùng duyệt. Đây là kế hoạch, chưa phải phê duyệt huấn luyện hay triển khai.

## Bản cập nhật theo yêu cầu nhập tay và giao diện ngày 30 tháng 11

Phần này thay thế các lựa chọn tương ứng ở bản kế hoạch ban đầu: dùng nhãn tái dựng theo năm ở mức benchmark học thuật; bản đầu chỉ nhập tay, không CSV/batch; thiết kế kết quả đẹp và dễ hiểu được coi là tiêu chí nghiệm thu. CSV/batch/PDF/lịch sử lưu kết quả và lấy dữ liệu HOSE/HNX để giai đoạn sau. Các test, endpoint và file chỉ phục vụ CSV/batch trong Task 3/4 chưa thực hiện ở bản đầu. Task 1–5 giữ thứ tự phụ thuộc nhưng áp dụng đặc tả cập nhật bên dưới.

### A Nhãn huấn luyện và năm mục tiêu

- Nguồn cố định và bằng chứng: `docs/bankruptcy/event-evidence-audit.json` và `2026-11-30-event-feasibility-review.md`; không sử dụng status_label trực tiếp như nhãn theo năm.
- Với công ty failed, khai báo `inferred_event_year = max(year) + 1`, `evidence_level = aggregate_consistent`, không giả vờ có ngày sự kiện pháp lý.
- Với hồ sơ năm t: target_year=t+1; y=1 nếu công ty failed và inferred_event_year==target_year. Mỗi công ty failed có tối đa một dòng dương trong toàn bộ bảng.
- y=0 chỉ khi tồn tại quan sát đúng năm t+1 và không có sự kiện suy luận ở target_year, theo giả định theo dõi của benchmark. Các dòng còn lại là unknown, không đưa vào train/validation/test. Quan sát kế tiếp cách 2 năm không đủ để tự coi năm liền sau là âm.
- Kết quả này là sự kiện suy luận theo dataset; xuất hiện ở năm sau không phải kiểm chứng pháp lý độc lập. Không tuyên bố năm dương chính là sự kiện phá sản đầu tiên nếu nguồn không xác nhận.
- Primary analysis chỉ dùng target_year<=2018, tránh dựa vào cửa sổ 2019 ngoài kỳ dữ liệu báo cáo. 36 trường hợp failed kết thúc năm 2018 được giữ riêng cho sensitivity analysis với nhãn nguồn hỗ trợ, không trộn vào test chính. Không tự coi chúng sai.
- Xuất `label_audit.csv`: company_id, feature_year, target_year, raw_status, last_observed_year, inferred_event_year, target, eligibility_reason, evidence_level và source_hash. Khóa ID không được dùng làm feature.
- Test bắt buộc: dòng failed xa sự kiện là âm khi có theo dõi đúng năm; dòng failed cuối là dương; dòng cuối alive là unknown; năm bị khuyết không được dùng dòng kế tiếp thay t+1; y không thay đổi khi thứ tự dòng bị xáo trộn; số dương tối đa một mỗi failed; không mẫu target 2019 trong primary.

### B Chia tập và chống rò rỉ

Chốt split theo năm mục tiêu, không theo thứ tự dòng:

| Tập | Năm mục tiêu | Năm đặc trưng |
| --- | --- | --- |
| Train | 2000–2011 | 1999–2010 |
| Khoảng cách | 2012 | 2011 |
| Validation | 2013–2014 | 2012–2013 |
| Khoảng cách | 2015 | 2014 |
| Test | 2016–2018 | 2015–2017 |

CV trong train theo expanding windows: fit target<=2004, validate 2006; fit<=2006, validate 2008; fit<=2008, validate 2010. Mỗi fold có một năm mục tiêu cách; nếu một fold thiếu lớp, dừng cấu hình đó và báo thay vì tự chuyển sang random split. Fit imputer/clip/scaler trong từng fold.

Công ty có thể xuất hiện ở nhiều giai đoạn vì đây là đánh giá dự báo theo thời gian trên panel, không phải đảm bảo công ty mới. Báo cáo riêng metric test cho công ty chưa xuất hiện trong train/validation, số lượng và số dương thực tế; nếu quá ít để kết luận thì ghi không đủ mẫu, không đổi split sau xem test. Không sử dụng split StratifiedGroupKFold của nhánh status model trong thí nghiệm primary này.

Trước search phải xuất split summary và kiểm tra: max target train < min feature validation; max target validation < min feature test. Mọi số lượng sau lọc phải tính thật, không lấy 78.682 làm số mẫu train.

### C Đặc trưng, model và ngưỡng

Bản đầu nhận đầy đủ 18 số liệu một năm, input contract theo bảng chỉ tiêu tác giả đã đối chiếu. Huấn luyện trực tiếp theo contract 18 biến và cùng pipeline inference; không ép dùng 24 tỷ số của mô hình Việt Nam. Không lấy year/company_name/status làm feature. Nếu thử tỷ số thay thế thì là experiment version riêng, không thêm tự phát sau khi xem test.

Dummy, LR, RF và HGB theo grid ở thiết kế ban đầu, lựa chọn bằng AP trên temporal CV. Nếu AP chênh lệch trong sai số thì nêu tradeoff, không kết luận vượt trội khi chưa có bằng chứng. Chọn threshold trên validation theo F2 như quy tắc đã ghi. Primary release giữ nguyên estimator đã đánh giá trên test; không refit test rồi gắn metric cũ.

Hai lớp học: 0=không ghi nhận sự kiện suy luận ở năm tiếp theo trong phạm vi theo dõi; 1=có sự kiện suy luận ở năm tiếp theo. Nhãn UI: `score >= threshold` là “Vượt ngưỡng cảnh báo”; còn lại “Dưới ngưỡng cảnh báo”. Không dùng “an toàn”, “sẽ phá sản” hoặc ngưỡng 0,5 mặc định. Không tạo ba/bốn mức tùy ý. Dữ liệu không hợp lệ/ngoài phạm vi là trạng thái dữ liệu, không phải lớp thứ ba của mô hình.

Đánh giá AP, ROC-AUC, precision/recall/F1/F2, confusion, prevalence, Brier/reliability và bootstrap 1.000 lần theo công ty; phân tích false positives/negatives và từng năm. Primary calibrated=false, UI gọi là điểm mô hình. Không gọi score=0,7 là 70% khả năng phá sản. Không hứa AUC, F2 hoặc độ trễ trước khi đo.

### D Đơn vị và phạm vi người dùng

Trước bật form nhập tiền phải kiểm chứng đơn vị và dấu đúng phiên bản dữ liệu. Nếu chưa giải quyết được thì không triển khai tùy chọn VND/USD tự do hoặc chuyển đổi ngầm. Contract phải có input_unit và lời giải thích rõ, API từ chối unit khác. Bản đầu một đơn vị duy nhất đã được xác minh; model-info cung cấp unit cho UI. Đây là cổng dữ liệu có thể chặn phát hành công khai form, dù prototype dùng fixture dataset vẫn chạy được.

Thị trường là trường thông tin cho diễn giải (Mỹ/Việt Nam/khác), không thay mô hình. Việt Nam và khác có thông báo ngắn: “Mô hình học từ dữ liệu doanh nghiệp Mỹ; kết quả tại thị trường này chưa được kiểm chứng.” Không tự ghép dữ liệu hồ sơ HOSE/HNX.

### E Thiết kế giao diện nhập tay

Phong cách: dashboard tài chính hiện đại, rõ chữ và số, dùng token/theme hiện tại, Be Vietnam Pro cho nội dung và IBM Plex Mono cho số; icon Phosphor, Recharts và component UI hiện có. Accent thương hiệu cho thao tác; amber/đỏ chỉ thể hiện cảnh báo, teal cho yếu tố giảm điểm. Không dùng màu làm phương tiện phân biệt duy nhất. Không thêm ảnh minh họa, 3D hoặc hiệu ứng nền ảnh hưởng đọc số liệu.

Route `#/bankruptcy`, sidebar “Dự báo phá sản”. Tiêu đề trang “Dự báo rủi ro phá sản”. Một dòng giới thiệu, link mở “Phạm vi mô hình”. Model version hiển thị nhỏ; technical details chỉ trong phần mở rộng, không bắt người dùng hiểu SHA/AP/SHAP để sử dụng.

Desktop >=1024px chia hai vùng: form 7/12 và panel hướng dẫn/kết quả 5/12. Panel có thể sticky chỉ khi vừa viewport; không sticky toàn bộ biểu đồ dài làm che nội dung. Tablet/mobile một cột; sau dự báo có link tới kết quả và focus heading kết quả, không cuộn bất ngờ nếu người dùng đang sửa input. Max content width 1280px; kiểm tra 375, 768, 1024, 1440px và zoom 200%.

Thông tin hồ sơ: tên tùy chọn, năm báo cáo bắt buộc, thị trường, đơn vị cố định. Năm là metadata, không feature; chưa biết ngày công bố nên mô tả mục tiêu là năm tài chính tiếp theo theo benchmark, không “12 tháng từ hôm nay”.

18 trường chia 5 nhóm: tài sản (4), nợ và lợi nhuận giữ lại (4), hoạt động kinh doanh (5), EBIT/EBITDA/khấu hao/lợi nhuận ròng (4), vốn hóa (1). Không dùng wizard khóa người dùng vào từng bước; cho mở/tắt nhóm, nhóm lỗi tự mở. Có chỉ báo “Đã nhập 12/18 chỉ tiêu”, không nhầm thành độ tin cậy dự báo. Label luôn nhìn thấy; mô tả một câu và trợ giúp bấm/chạm được cho EBITDA/vốn hóa. Ô nhập không tự định dạng gây nhảy caret; parse theo quy tắc công bố, không đoán 1.234 là 1,234 hay 1234 khi chưa xác định locale. Dùng định dạng hiển thị vi-VN khi blur, lưu số chuẩn khi gửi.

Nút chính “Phân tích rủi ro”, phụ “Xóa dữ liệu”; xóa dữ liệu đã nhập cần cơ chế hoàn tác hoặc xác nhận gọn. Nút “Điền dữ liệu minh họa” dùng fixture có provenance, gắn nhãn dữ liệu mẫu và không ngụ ý đây là doanh nghiệp thật. Không gắn nhãn kết quả thật vào fixture.

Validation ô trống, 0, âm hợp lệ, mẫu số/quan hệ kế toán chỉ kiểm khi contract xác định rõ. Không ép lợi nhuận hoặc vốn chủ dương. Phân biệt lỗi chặn với cảnh báo khác phân bố train. Với raw scale phụ thuộc unit, phân vị chỉ dùng khi unit đã kiểm chứng. Không từ chối cứng chỉ vì điểm ngoài min/max train. Không tính hoặc hiển thị “độ tin cậy” từ khoảng cách threshold.

### F Kết quả và biểu đồ

1. Card kết luận: badge có icon + nhãn hai mức, điểm 0–1 với 3 chữ số thập phân, threshold cùng đơn vị và một câu “Điểm đạt/vượt ngưỡng cảnh báo của mô hình” hoặc “Điểm dưới ngưỡng; không đồng nghĩa không có rủi ro”. Không ngầm đổi thành phần trăm.
2. Thanh điểm ngang có trục cố định 0–1, vạch threshold và marker score, label trực tiếp, khoảng cách số score-threshold. Cận threshold, score=0/1 và trùng threshold vẫn đọc được. Hai vùng nền dịu; không biến thành gauge nhiều mức thiếu căn cứ. Có bảng/số thay thế cho screen reader.
3. Biểu đồ yếu tố ảnh hưởng: mặc định top 8 theo trị tuyệt đối, thanh ngang phân kỳ quanh 0, nhãn tiếng Việt, icon/mũi tên và màu tăng/giảm điểm, tooltip có giá trị đầu vào và hướng ảnh hưởng. Với SHAP dùng không gian log-odds phải nói “mức đóng góp vào điểm”, không ghi đơn vị %; giải thích là mô hình chứ không phải quan hệ nhân quả. Có “Xem tất cả 18 yếu tố” và bảng dữ liệu thay thế. Explainer phải khớp estimator chiến thắng; không trả explanation giả khi model không hỗ trợ.
4. Waterfall chi tiết là phần mở rộng nếu adapter giải thích đáp ứng kiểm tra cộng tính: base_value + toàn bộ đóng góp = raw output tương ứng. Nếu gom top8 phải thêm cột “Các yếu tố còn lại” để tổng không sai. Không vẽ waterfall trực tiếp trên probability khi SHAP đang giải thích log-odds.
5. Card “Số liệu đã sử dụng” cho phép mở bảng 18 trường để rà soát; card phạm vi hiển thị năm báo cáo/năm mục tiêu, mô hình học từ Mỹ, nhãn tái dựng. Không lấp giao diện bằng toàn bộ cảnh báo kỹ thuật.
6. Phần “Mô hình được đánh giá thế nào?” mở khi cần, có số test thật và precision/recall giải thích bằng ngôn ngữ đếm; ROC/PR/confusion nằm ở phần này, không giả là biểu đồ riêng của công ty vừa nhập. Không vẽ đường xu hướng nhiều năm từ một hồ sơ.

Animation 180–250ms bằng opacity/transform, chỉ animate marker khi có kết quả mới, không chạy lặp. Tôn trọng prefers-reduced-motion. Tooltip dùng được khi chạm/bàn phím; hình có nhãn, legend và bảng tương ứng. Skeleton giữ chỗ, button có loading, không giả thanh tiến độ train khi chỉ đang inference.

State: chưa nhập, đang nhập, lỗi dữ liệu, đang dự báo, có kết quả, kết quả cũ sau sửa input, API lỗi, model chưa sẵn sàng và thiếu giải thích. Khi input thay đổi, đánh dấu “Số liệu đã thay đổi — cần dự báo lại”, không để badge cũ trông như kết quả của dữ liệu mới; hủy request hoặc bỏ response sai request_id/input_revision.

### G Cấu trúc triển khai bổ sung

Ngoài các file Task 1–5: create `research/bankruptcy/labels.py`, `research/bankruptcy/tests/test_labels.py`, `frontend/src/components/bankruptcy-charts.tsx`, `frontend/src/lib/bankruptcy-input.ts`, `frontend/src/bankruptcy.css`, `frontend/tests/bankruptcy-input.test.mjs`; không tạo file bankruptcy-import hoặc batch trong bản đầu. Thêm test frontend stale result, phân tích số theo locale và threshold boundary; thêm E2E tương tác form thực tế khi có browser runner sẵn, nếu chưa có ghi rõ kiểm tra trình duyệt thủ công trong QA thay vì tuyên bố unit test đã chứng minh layout.

Contract API bản đầu: GET `/api/v1/bankruptcy/model-info`; POST `/api/v1/bankruptcy/predict` body `{features:{X1:...X18},input_unit,market,report_year,display_name?}`. Kết quả có input_revision do client quản lý; API trả score, prediction, threshold_used, model_version, target_definition, target_year, horizon_basis=`fiscal_year_dataset_convention`, calibrated=false, input_unit, scope_warning, contributions, explanation_space, base_value, explanation_status. year không được vượt năm hiện tại; không tuyên bố point-in-time forecast từ report_year khi thiếu ngày công bố. `display_name` không gửi vào mô hình và không log raw features.

Dataset metadata dùng `inferred_event_year` khác trường năm mục tiêu của hồ sơ nhập, tránh ngụ ý user có sự kiện đã xảy ra. API giữ điểm và label tính từ score>=threshold một nguồn; frontend không tự đặt ngưỡng hoặc tạo label khác backend.

### H Thứ tự bàn giao và nghiệm thu

1. Khóa contract + nhãn + split summary; đơn vị chưa xác minh phải được nêu như blocker phát hành form tiền.
2. Train, đánh giá, đóng gói artifact và explainer; không lấy model dummy để trình bày là model hoàn thành.
3. API đơn lẻ và test parity; failure của model phụ không phá readiness và nghiệp vụ kiệt quệ hiện tại.
4. Form nhập tay và result chart theo đặc tả; QA desktop/mobile/sáng/tối, keyboard, zoom, reduced-motion, số dài, score=threshold, góp âm/dương, explainer unavailable.
5. Tích hợp Docker, regression/E2E, hướng dẫn sử dụng, số liệu thực nghiệm và ảnh cho báo cáo.

Nghiệm thu sản phẩm: người dùng đọc được kết luận và vị trí so với ngưỡng ngay; xem được ít nhất các yếu tố ảnh hưởng chính khi model hỗ trợ; tự tìm/sửa trường lỗi; luôn biết dữ liệu đang dùng đơn vị gì; không nhầm điểm thành xác suất hoặc kết quả thử nghiệm Việt Nam thành kết quả đã được kiểm chứng. Nghiệm thu kỹ thuật theo checklist cũ với phạm vi nhập tay mới; chạy lệnh thực tế và lưu kết quả, chưa có lần chạy thì không ghi PASS.

## Thiết kế đề xuất

### Phạm vi và lựa chọn

Người dùng muốn bổ sung dự báo phá sản để hoàn thiện đồ án RiskDesk. Đề xuất màn hình riêng `#/bankruptcy`, gồm thông tin model, nhập 18 chỉ tiêu có tên tiếng Việt, nhập CSV, kết quả và giải thích. Không thay mô hình kiệt quệ và không dùng chung ngưỡng.

Các hướng đã cân nhắc: (1) màn hình riêng nhận đầu vào đúng contract Kaggle, là hướng đề xuất; (2) gắn điểm phá sản vào hồ sơ HOSE/HNX, đòi hỏi ánh xạ và kiểm chứng chuyển thị trường nên để sau; (3) trộn nhãn Kaggle và proxy Việt Nam vào một model, không phù hợp vì hai mục tiêu khác nhau.

### Bằng chứng dữ liệu đã kiểm tra ngày 30 tháng 11 năm 2026

- File nguồn: `F:/FinGuard/data/american_bankruptcy.csv`.
- SHA256: `cff2c899a97ecd629415cb22f59186000e74e1c0a78cfae036c0a53025419b5e`.
- 78.682 dòng, 8.971 company_name, năm 1999–2018, 18 cột số X1–X18.
- 609 công ty failed; 5.220 dòng failed và 73.462 dòng alive.
- Không có khóa company_name/year trùng. Tất cả công ty có status_label không đổi qua các năm.
- File không có ngày phá sản hay ngày công bố. Ví dụ C_1020 mang failed từ 1999 đến 2004. Không thể trực tiếp hiểu mọi dòng failed là sự kiện năm sau.
- README nguồn hiện ghi 8.262 công ty và mô tả nhãn theo sự kiện, khác số đếm và cấu trúc nhãn của file này. Phải ghi nhận sai khác phiên bản, không dùng mô tả nguồn thay cho kiểm tra file.
- Nguồn đối chiếu: https://github.com/sowide/bankruptcy_dataset và https://doi.org/10.3390/fi14080244.

### Cổng quyết định về nhãn

Ưu tiên xác minh phiên bản/logic benchmark bằng tài liệu và mã nguồn tác giả. Chỉ gọi đầu ra là phá sản trong một năm khi có bằng chứng đủ để tái tạo cửa sổ sự kiện và xử lý kiểm duyệt phải. Không mặc định max(year)+1 là năm phá sản; không coi công ty alive là sống mãi sau 2018.

Nếu chưa giải quyết được, vẫn có thể xây bản nghiên cứu phân loại nhãn failed/alive cấp doanh nghiệp với giao diện ghi rõ “Mô hình nghiên cứu theo nhãn trạng thái trong bộ dữ liệu Mỹ; chưa xác định thời hạn phá sản”. Không hiển thị năm phá sản hoặc xác suất phá sản một năm. Khi có dữ liệu sự kiện đáng tin cậy, nâng phiên bản contract và huấn luyện lại bài toán theo thời hạn. Hai hướng nhãn không được tự động thay thế nhau hoặc so metric như cùng một bài toán.

### Contract đầu vào và đầu ra

Đối chiếu bảng 2 bài báo trước khi khóa contract: X1 tài sản ngắn hạn; X2 giá vốn; X3 khấu hao; X4 EBITDA; X5 tồn kho; X6 lợi nhuận ròng; X7 phải thu; X8 vốn hóa thị trường; X9 doanh thu thuần; X10 tổng tài sản; X11 nợ dài hạn; X12 EBIT; X13 lợi nhuận gộp; X14 nợ ngắn hạn; X15 lợi nhuận giữ lại; X16 tổng doanh thu; X17 tổng nợ phải trả; X18 chi phí hoạt động. Không nhầm X2 là tổng tài sản.

Phải xác minh đơn vị tiền, hệ số quy đổi, dấu và quan hệ kế toán cho đúng file trước khi công bố form nhập số tiền. Nếu chưa xác minh đơn vị, chỉ cho nhập đúng giá trị theo contract dataset và chỉ rõ giới hạn; không nhận VND rồi âm thầm coi là USD. Không suy đoán mục thiếu từ mục có tên gần giống. X8 là vốn hóa, không tự lấy từ báo cáo tài chính.

API nhận đủ X1–X18 dưới dạng số hữu hạn; company_name và year chỉ là metadata, không dùng làm feature. Form/CSV không nhận status_label làm đầu vào. Bản đầu không dùng lag nên mỗi hồ sơ cần một năm số liệu, không ép dùng hai năm như luồng kiệt quệ.

Kết quả: score trong [0,1], prediction, threshold_used, model_version, artifact_sha256, target_definition, horizon_years (null khi không chứng minh được), calibrated, scope, contributions, explanation_status. Score không được diễn đạt là xác suất đã kiểm chứng khi chưa hiệu chuẩn/đánh giá tương ứng. Hai nhóm hiển thị là “Vượt ngưỡng cảnh báo” và “Dưới ngưỡng cảnh báo”; không gọi nhóm dưới ngưỡng là chắc chắn an toàn.

### Học và đánh giá

- Nếu còn dùng nhãn failed/alive không đổi theo công ty: chia công ty phân tầng 60/20/20, seed 42; toàn bộ lịch sử một công ty thuộc đúng một tập. Tối ưu trong train bằng StratifiedGroupKFold 3 folds. Đây là đánh giá nhận diện nhãn trên công ty chưa thấy, không phải backtest một năm theo thời gian. Báo cáo metric theo dòng và theo công ty, ghi rõ cách tổng hợp.
- Nếu đã xác minh nhãn sự kiện: khóa split train/validation/test theo thời gian và xử lý censoring trước khi train; dự kiến mốc 1999–2011 / 2012–2014 / 2015–2018 chỉ được dùng sau kiểm tra thời hạn nhãn không vượt ranh giới. Thêm đánh giá công ty chưa thấy; không bắt buộc hai phép chia có cùng mẫu.
- Baseline: DummyClassifier; LogisticRegression; RandomForestClassifier; HistGradientBoostingClassifier. Không cần thêm XGBoost/LightGBM ở bản đầu.
- Grid tối đa 8 cấu hình/model: LR C=[0.1,1,10], class_weight=[null,balanced]; RF n_estimators=200, max_depth=[6,null], min_samples_leaf=[5,15], class_weight=[null,balanced]; HGB max_iter=150, learning_rate=[0.05,0.1], max_leaf_nodes=[7,15], class_weight=[null,balanced]. Seed 42, n_jobs=1 khi cần tái lập.
- Tiền xử lý nằm trong Pipeline và fit từng fold; không SMOTE trước chia tập. LR dùng RobustScaler; chính sách impute/clip chỉ được học từ train. API bản đầu yêu cầu đủ 18 số; artifact vẫn lưu chính sách dữ liệu thiếu của nghiên cứu.
- Chọn model bằng AP trung bình CV; hòa ưu tiên LR, HGB rồi RF. Validation chọn ngưỡng tối đa F2, hòa chọn precision cao hơn rồi ngưỡng lớn hơn. Không chọn lại bằng test.
- Bản đầu không hiệu chuẩn: calibrated=false, hiển thị điểm mô hình. Nếu bổ sung calibration sau này cần tập riêng hoặc cross-fitting theo nhóm/thời gian, không dùng chung dữ liệu fit calibrator và báo cáo chất lượng của nó.
- Lưu AP, ROC-AUC, precision, recall, F1/F2, confusion matrix, prevalence, Brier, reliability plot theo đúng score chưa hiệu chuẩn; bootstrap theo công ty 1.000 lần để có khoảng bất định. Không hứa trước AUC hoặc recall.
- Altman là đối chứng bổ sung chỉ khi mapping/công thức/đơn vị đã kiểm chứng; không ép đưa vào bằng công thức sai.

### API và vận hành

Prefix `/api/v1/bankruptcy`, mọi endpoint yêu cầu tài khoản đăng nhập (viewer/analyst/admin). GET `/model-info`; POST `/predict` body `{features:{X1:...}}`; POST `/predict/batch` body `{rows:[{row_id,features}]}`; tối đa 200 hồ sơ/batch. Batch hợp lệ về envelope trả kết quả hoặc lỗi theo row_id, giữ thứ tự; không bỏ âm thầm dòng lỗi. Envelope sai/ngoài giới hạn trả 422.

Model cố định theo release có manifest SHA256; settings `BANKRUPTCY_MODEL_PATH` và `BANKRUPTCY_MANIFEST_PATH` riêng. Không promote vào registry đang dùng cho kiệt quệ, không tạo migration ở bản đầu. Dùng app.state.bankruptcy_model và nạp độc lập: thiếu/hỏng model chỉ endpoint phá sản trả 503; hệ thống kiệt quệ vẫn phục vụ. Không thay semantics /ready hiện tại. Model-info trả 503 khi artifact không hợp lệ; UI hiện trạng thái chưa sẵn sàng.

Audit chỉ ghi metadata nghiệp vụ như version, số mẫu, status, thời gian; không log toàn bộ báo cáo tài chính. Không lưu lịch sử kết quả mới hoặc phát sinh alert HOSE/HNX ở phiên bản đầu.

## Global Constraints

- Chỉ lập kế hoạch ở lượt này; không train hoặc sửa mã sản phẩm.
- Giữ nguyên file CSV nguồn; thực thi sau sẽ tạo snapshot theo hash trong RiskDesk nếu điều khoản cho phép.
- Không thay mô hình kiệt quệ, scores, watchlists hoặc cảnh báo hiện tại.
- Thiếu bằng chứng năm sự kiện: horizon_years=null; không nói “phá sản năm tới”.
- Thiếu bằng chứng đơn vị: không tự quy đổi USD/VND.
- Test giữ riêng khỏi lựa chọn model/ngưỡng; mọi seed, split ID và phiên bản phải lưu lại.
- Python 3.11; ưu tiên sklearn/runtime dependencies hiện có, frontend Node.js 24 theo CI.

## Review Focus

- Nhãn failed xuyên lịch sử bị hiểu sai thành sự kiện năm sau: audit và kiểm tra contract ở Task 1/2.
- Công ty lọt vào cả train và test: assertion giao tập company_name rỗng ở Task 2.
- Sai đơn vị hoặc thiếu vốn hóa: unit contract và UI validation ở Task 1/4.
- Artifact phá sản làm thay thế model kiệt quệ: kiểm thử startup và độc lập state ở Task 3/5.
- CSV dòng lỗi hoặc response cũ bị gắn vào hồ sơ mới: kiểm thử row_id, thứ tự và hủy request ở Task 4.

## Task 1: Audit dữ liệu và khóa contract

**Files:** Create `research/bankruptcy/audit.py`, `research/bankruptcy/contracts.py`, `research/bankruptcy/source_contract.json`, `docs/bankruptcy/data-audit.md`, `research/bankruptcy/tests/test_contracts.py`; update `.gitignore` nếu cần bỏ qua dữ liệu/cache.

**Interfaces:** `audit_dataset(path: Path) -> dict`; `validate_contract(contract: dict) -> None`. Contract có source_sha256, feature_order, feature meanings/units, target_definition, horizon_years, event_evidence và split_strategy.

- [ ] Viết test fixture: duplicate company/year, failed không đổi, status lạ, thiếu cột, NaN/inf, hash khác và thiếu bằng chứng horizon.
- [ ] Chạy `python -m pytest research/bankruptcy/tests/test_contracts.py -v`, xác nhận fail do chức năng chưa có.
- [ ] Triển khai audit và đối chiếu định nghĩa X1–X18, đơn vị, phiên bản nguồn; báo cáo tỷ lệ failed theo dòng và công ty riêng.
- [ ] Chốt một trong hai định nghĩa nhãn theo cổng quyết định; nếu yêu cầu một năm nhưng thiếu sự kiện, dừng phần huấn luyện theo thời hạn và báo rõ thiếu dữ liệu gì.
- [ ] Chạy lại test; chạy `python -m research.bankruptcy.audit --input F:/FinGuard/data/american_bankruptcy.csv --output artifacts/bankruptcy/audit.json`; đối chiếu số đếm với tài liệu này.
- [ ] Commit riêng dữ liệu audit/contract, không commit dữ liệu nếu chưa kiểm tra điều khoản.

## Task 2: Pipeline huấn luyện và artifact tái lập

**Files:** Create `research/bankruptcy/data.py`, `research/bankruptcy/train.py`, `research/bankruptcy/evaluate.py`, `research/bankruptcy/tests/test_training.py`, `bankruptcy_prediction.ipynb`; generate `release/bankruptcy/model.joblib`, `metadata.json`, `feature_contract.json`, `manifest.json`, `metrics.json`; update `research/Dockerfile` nếu cần đưa pipeline vào môi trường nghiên cứu.

**Interfaces:** `make_splits(frame, contract, seed=42) -> dict[str, DataFrame]`; `train_release(input_path: Path, output_dir: Path, contract: dict) -> dict`. Bundle gồm pipeline, ordered feature_names, threshold, target_definition, model_version. Manifest liên kết hash tất cả file release.

- [ ] Viết test chia tập không trùng nhóm cho status model; giữ ranh giới feature/label nếu dùng event model; kiểm tra preprocess không thấy validation/test; thiếu một lớp phải báo lỗi rõ.
- [ ] Chạy `python -m pytest research/bankruptcy/tests/test_training.py -v`, xác nhận fail trước triển khai.
- [ ] Triển khai pipeline, CV/grid, chọn model và ngưỡng như đặc tả; lưu split IDs trước search và snapshot kết quả validation trước mở test.
- [ ] Thêm kiểm thử serialize/reload cho cùng score, đúng thứ tự feature và không dùng company_name/year/status_label làm feature.
- [ ] Chạy test rồi `python -m research.bankruptcy.train --input F:/FinGuard/data/american_bankruptcy.csv --contract research/bankruptcy/source_contract.json --output release/bankruptcy`; notebook gọi chung code thay vì duy trì pipeline thứ hai.
- [ ] Lưu bảng so sánh, PR/ROC, confusion, reliability và bootstrap; báo cáo trung thực nếu không tốt hơn baseline. Chưa phát hành như model có chất lượng được xác nhận nếu không có lợi ích rõ trên validation và test.
- [ ] Commit code và release đã kiểm tra hash. Không refit trên test trong bản đầu; API dùng đúng estimator đã đánh giá.

## Task 3: API phá sản độc lập

**Files:** Create `backend/app/modules/bankruptcy/{__init__,schemas,loader,service,router}.py`, `backend/tests/modules/test_bankruptcy.py`; modify `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/api/router.py`, `.env.example`, `.env.production.example`.

**Interfaces:** `load_bankruptcy_release(model_path: Path, manifest_path: Path) -> BankruptcyModel`; `BankruptcyService.predict(features: dict[str,float]) -> BankruptcyResult`; router theo đặc tả trên. Dùng loader/SHAP helpers hiện có khi contract tương thích, không đổi hành vi inference cũ.

- [ ] Viết API tests 401, viewer được dự báo, field thừa/thiếu, boolean thay số, NaN/inf, feature order, batch 0/201 dòng, batch có dòng lỗi; startup thiếu/hỏng/hash sai model phá sản nhưng inference cũ còn dùng được.
- [ ] Chạy `python -m pytest backend/tests/modules/test_bankruptcy.py -v` trong môi trường test của backend, xác nhận fail trước triển khai.
- [ ] Triển khai schema strict, state riêng, checksum validation, endpoint, audit metadata và errors 422/503.
- [ ] Với HGB dùng TreeSHAP; LR dùng đóng góp tuyến tính trong log-odds; RF chỉ phát hành giải thích khi thêm adapter TreeSHAP được kiểm thử. Trả explanation_status thay vì bịa đóng góp khi unsupported.
- [ ] Kiểm tra base_value + contributions tái tạo đúng đầu ra ở không gian được công bố; không cộng log-odds rồi mô tả là phần trăm xác suất.
- [ ] Chạy tests, xác nhận API score khớp offline score; commit.

## Task 4: Màn hình dự báo phá sản

**Files:** Create `frontend/src/pages/bankruptcy.tsx`, `frontend/src/components/bankruptcy-form.tsx`, `frontend/src/components/bankruptcy-result.tsx`, `frontend/src/lib/bankruptcy-import.ts`, `frontend/tests/bankruptcy.test.mjs`; modify `frontend/src/App.tsx`, `frontend/src/lib/api.ts`, `frontend/src/lib/generated-api.ts`.

**Interfaces:** `parseBankruptcyCsv(text: string, contract: BankruptcyContract): ImportResult`; `ImportResult` có validRows và errors theo dòng/cột. Dùng request/session component và style của RiskDesk. Backend model-info là nguồn contract hiển thị.

- [ ] Viết tests CSV BOM/CRLF, header sai/trùng, thiếu cột, ô rỗng, nonfinite, hơn 200 dòng; không đổi lỗi ô trống thành số 0.
- [ ] Chạy `npm test` trong frontend, xác nhận test mới fail trước triển khai.
- [ ] Thêm route/sidebar, form tên Việt + mã X + đơn vị đã xác minh, CSV template, preview/lỗi từng dòng, gửi các dòng hợp lệ khi người dùng chủ động chọn.
- [ ] Hiện điểm/ngưỡng/version/phạm vi/calibrated và yếu tố đóng góp có dấu; không dùng đồng hồ xác suất một năm nếu horizon null. Không có button lấy số liệu HOSE/HNX.
- [ ] Khi sửa đầu vào thì đánh dấu kết quả cũ, hủy/bỏ qua response cũ; loading/error/empty/503 rõ ràng, hỗ trợ bàn phím và mobile.
- [ ] Chạy API rồi `npm run generate:api`; chạy `npm test` và `npm run build`; kiểm tra trực quan sáng/tối, form dài, CSV lỗi, batch hỗn hợp và model chưa sẵn sàng; commit.

## Task 5: Đóng gói, E2E và tài liệu đồ án

**Files:** Modify `backend/Dockerfile`, `compose.yaml`, `compose.override.yaml`, `.dockerignore`, `backend/tests/real_data_e2e.py`, `.github/workflows/ci.yml`, `README.md`, `backend/README.md`, `frontend/README.md`; create `docs/bankruptcy/evaluation.md`, `docs/bankruptcy/report-update-checklist.md`.

**Interfaces:** Compose truyền hai đường dẫn BANKRUPTCY riêng; Docker chỉ copy release phục vụ inference, không copy CSV huấn luyện. Script E2E dùng fixture số liệu có provenance, gọi endpoint và đối chiếu offline score.

- [ ] Thêm tests hash release, offline/API parity, độc lập model kiệt quệ, audit không chứa input tài chính và retry khởi động khi model phụ lỗi.
- [ ] Chạy tests để xác nhận fail; cập nhật Docker/Compose và E2E.
- [ ] Chạy `pwsh -File backend/tests/run-real-data-e2e.ps1 -BackendRegression` từ root; chạy `npm test` và `npm run build` ở frontend. Thêm research tests vào CI bằng image nghiên cứu nếu môi trường backend chưa có dependencies cần thiết.
- [ ] Smoke test web: đăng nhập viewer → nhập fixture → dự báo → đối chiếu score/version; CSV đúng/sai; dừng model phụ không làm luồng kiệt quệ lỗi.
- [ ] Ghi số liệu thực nghiệm thật, chia tập, ý nghĩa nhãn, nguồn/license, đơn vị, giới hạn và ảnh giao diện. Checklist sửa Word gồm mục tiêu, dữ liệu, nhãn, mô hình, API/use case, thực nghiệm, kiểm thử và kết luận; chưa sửa Word trong phạm vi tính năng này.
- [ ] Commit các thay đổi; bàn giao diff, lệnh tái lập và kết quả kiểm tra. Không tự publish hoặc merge.

## Tiêu chí nghiệm thu

1. Có audit và contract xác nhận đúng file, feature, nhãn, đơn vị; không tuyên bố thời hạn không có bằng chứng.
2. Pipeline tái lập; splits, params, seed, metrics, artifact và hash liên kết được.
3. Không trùng công ty giữa tập khi dùng nhãn status; không rò rỉ thời gian/nhãn nếu dùng event.
4. Web nhập tay/CSV chạy cùng artifact với offline, có giải thích hoặc trạng thái thiếu giải thích rõ.
5. Lỗi dữ liệu không bị chấm âm thầm; model phụ lỗi không làm hỏng nghiệp vụ hiện tại.
6. Backend/frontend/E2E cần thiết chạy đạt và kết quả được ghi lại.
7. Chưa có số liệu test: không hứa mức chính xác; hiệu năng kém phải công bố và giữ trạng thái nghiên cứu.

## Các quyết định cần người dùng duyệt khi chuyển sang thực hiện

Cập nhật bằng chứng ngày 30/11: xem `docs/bankruptcy/2026-11-30-event-feasibility-review.md`. Đã đối chiếu CSV gốc và Table 1: tổng công ty và số failed có năm cuối t đều khớp bảng tác giả năm t+1 ở đủ 20 năm. Điều này hỗ trợ đề xuất benchmark với năm sự kiện suy luận; chưa xác minh sự kiện pháp lý theo từng công ty hoặc thời điểm công bố. Cổng nhãn một năm vẫn chưa tự động được thông qua; không chuyển hướng triển khai khi chưa chốt mức bằng chứng mong muốn.

- Đồng ý màn hình riêng, trước mắt nhập đủ 18 chỉ tiêu và CSV, chưa chấm HOSE/HNX.
- Đồng ý cổng xác minh nhãn: nếu file chưa hỗ trợ horizon, triển khai bản nghiên cứu failed/alive có nhãn phạm vi rõ; hoặc bổ sung nguồn sự kiện trước khi tiếp tục mục tiêu một năm.
- Phương thức thực hiện đề xuất: triển khai trực tiếp từng task trong cùng chat, kiểm tra trước khi chuyển bước. Chưa cần chia subagent.
