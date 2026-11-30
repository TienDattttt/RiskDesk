# Kiểm tra khả năng dự báo phá sản năm tiếp theo

Ngày kiểm tra: 30 tháng 11 năm 2026. Phạm vi: dữ liệu và bằng chứng nguồn, chưa huấn luyện hoặc thay đổi chức năng web.

## Kết luận

Có bằng chứng mạnh để đề xuất một thí nghiệm hồi cứu với năm sự kiện được tái dựng theo quy ước của dataset tác giả. Chưa có đủ bằng chứng để gọi đây là tập sự kiện pháp lý đã xác minh từng doanh nghiệp, hoặc tuyên bố dự báo đúng 12 tháng kể từ ngày sử dụng thông tin.

Không tự động thông qua cổng nhãn một năm của kế hoạch: người dùng cần phân biệt hai mức nghiệm thu. Một là benchmark học thuật với giả định năm sự kiện và giới hạn công bố rõ. Hai là xác minh sự kiện pháp lý và thời điểm công bố, cần dữ liệu bổ sung có định danh nối được. Cấp thứ hai chưa đạt với file hiện tại.

## 1 Dữ liệu người dùng và nguồn gốc

File `F:/FinGuard/data/american_bankruptcy.csv` có SHA256 `cff2c899a97ecd629415cb22f59186000e74e1c0a78cfae036c0a53025419b5e`.

Kiểm tra thực tế: 78.682 dòng; 8.971 công ty; 609 công ty failed; 5.220 dòng failed; 73.462 dòng alive; không trùng company/year; không công ty nào thay đổi status_label theo năm. Có 710 công ty thiếu ít nhất một năm trong khoảng từ quan sát đầu đến cuối.

Đã tải CSV tác giả ở commit `7f56a80b73c2f32582fcc01d28acb6adc665ae40`. File gốc có cùng 78.682 khóa công ty/năm, không có nhãn khác. So sánh toàn bộ 18 chỉ tiêu trên các khóa chung: chênh lệch tuyệt đối lớn nhất 0,000400000019 và không ô nào vượt 0,0005. Điều này hỗ trợ xác định bản người dùng là cùng dữ liệu được làm tròn, không chỉ trùng tiêu đề.

Nguồn cố định: https://raw.githubusercontent.com/sowide/bankruptcy_dataset/7f56a80b73c2f32582fcc01d28acb6adc665ae40/american_bankruptcy_dataset.csv

## 2 Đối chiếu bài báo và năm sự kiện

Bài báo tác giả năm 2022 định nghĩa phá sản theo Chapter 7/11 và mô tả năm tài chính trước sự kiện là mẫu dương cho năm tiếp theo. Figure 1 phân biệt năm số liệu 1999–2018 với năm sự kiện 2000–2019. Tuy nhiên cột status trong CSV lại cố định theo công ty.

Đã chép đủ 20 năm của Table 1 và đối chiếu hai chuỗi độc lập:

1. Tổng công ty có quan sát năm t trong CSV so với tổng công ty năm t+1 trong bảng: khớp 20/20 năm.
2. Số công ty failed có quan sát cuối năm t so với số phá sản năm t+1 trong bảng: khớp 20/20 năm, tổng 609.

Ví dụ: t=1999 cho 3 trường hợp năm 2000; t=2007 cho 59 trường hợp năm 2008; t=2008 cho 58 trường hợp năm 2009; t=2018 cho 36 trường hợp năm 2019.

Suy luận được hỗ trợ: `candidate_event_year = max(observed_year) + 1` cho nhóm failed có khả năng tái hiện quy ước benchmark tác giả. Đây là bằng chứng nhất quán cấp tổng hợp, không phải chứng nhận pháp lý cho từng mã C_i. Không dùng dòng cuối của công ty alive để suy ra có phá sản.

Nguồn: https://doi.org/10.3390/fi14080244 (Section 3, Figure 1, Table 1); đối chiếu mô tả tương tự tại https://doi.org/10.3390/fi16030079 (Section 4).

## 3 Những gì không xác minh được

- CSV không có bankruptcy_date, filing_date, accession number, ngày công bố hay ticker/tên pháp lý/CIK thật.
- README tác giả ghi dữ liệu không ẩn danh không được phát hành do giấy phép. Không có bảng ánh xạ công khai trong cây repository đã kiểm tra. Cây có README, license, CSV và ZIP; chưa tìm thấy mã dựng nhãn ở đó.
- Đã mở `dataset_paper.zip` tác giả tại commit `8bcd8db3b432b1fa6d65e26753b5c9fc6567438d`. Ba CSV tài chính có train 3.142 dòng (403 failed), validation 233 (27 failed), test 2.815 (72 failed), cùng dữ liệu văn bản. Trường mang tên cik vẫn chứa mã C1, C2, C3376... không phải CIK SEC có thể tra cứu trực tiếp. Không có ngày sự kiện pháp lý trong schema tài chính.
- Chưa xác nhận mapping mã C trong ZIP sang C_ trong CSV và không coi chúng giống nhau dựa trên phần số.
- 5.675 công ty alive kết thúc quan sát trước 2018. Việc không thấy doanh nghiệp trở lại chưa xác minh họ sống tiếp, bị thâu tóm, hủy niêm yết hay phá sản ngoài phạm vi theo dõi.
- 36 trường hợp failed kết thúc ở 2018 có năm sự kiện suy luận 2019 khớp bảng tác giả, nhưng chưa có hồ sơ độc lập xác nhận từng trường hợp.
- Thiếu ngày công bố nên năm báo cáo t không bảo đảm thông tin đã có trước sự kiện t+1, cũng không bảo đảm khoảng cách dự báo đủ 12 tháng.
- Con số 8.262 công ty trong bài báo khác 8.971 mã trong CSV; không tự sửa hoặc coi khác biệt đã giải quyết.

## 4 Khuyến nghị cho RiskDesk

Nếu chấp nhận phạm vi nghiên cứu benchmark: tạo bảng candidate_events riêng có company_id, inferred_event_year, evidence_level=`aggregate_consistent`, rule_version và source_hash. Không đặt evidence_level=`legally_verified`. Nhãn của mỗi dòng phải được tái dựng, không dùng status_label thô làm nhãn năm tiếp theo.

Trước huấn luyện phải báo cáo riêng: mẫu có theo dõi đủ kỳ, mẫu không đủ bằng chứng kết quả, số dương theo năm và độ nhạy khi bỏ các trường hợp biên. Không tự gán nhãn âm cho năm sau lần quan sát cuối của công ty alive. Không nối t với t+1 bằng dòng kế tiếp nếu bị thiếu năm. Không coi quan sát xuất hiện lại là bằng chứng pháp lý độc lập về không phá sản; ghi rõ giả định theo dõi của benchmark.

Train/validation/test phải chia theo năm mục tiêu (khác năm đặc trưng), khóa ngưỡng trước test và ghi rõ công ty có thể tái xuất hiện qua các giai đoạn. Có thêm đánh giá công ty chưa thấy. Chỉ diễn đạt “năm tài chính tiếp theo theo quy ước dataset”, không diễn đạt “12 tháng từ hôm nay” hay tự áp dụng cho HOSE/HNX.

Nếu yêu cầu mức sự kiện được kiểm chứng: cần nguồn có tên pháp lý/CIK, ngày nộp đơn, nguồn hồ sơ tòa án/SEC, ngày công bố báo cáo và cửa sổ theo dõi nhãn âm. BRD của Florida-UCLA-LoPucki có tên và Date Filed nhưng không có khóa nối từ C_i hiện tại; không thể ghép bằng năm hay sự giống nhau của số liệu. Khả năng tiếp cận dữ liệu BRD không giải quyết được thiếu mapping.

Nguồn sự kiện đã kiểm tra: https://www.lopucki.law.ufl.edu/spreadsheet.php ; https://www.lopucki.law.ufl.edu/frequently_asked_questions.php . Chưa tải hoặc ghép toàn bộ BRD, chưa xác minh sự kiện riêng lẻ nào của 609 mã.

## 5 Bằng chứng tái lập

Script: `docs/bankruptcy/event-evidence-audit.py`, chỉ đọc nguồn và xuất thống kê, không huấn luyện. Kết quả: `docs/bankruptcy/event-evidence-audit.json` có bảng đối chiếu đầy đủ 20 năm, hash, nguồn phiên bản cố định và schema gói tác giả.

Chạy từ môi trường Python có thư viện chuẩn: `python docs/bankruptcy/event-evidence-audit.py`. Script tải bản CSV gốc và ZIP đã pin, xác minh hash ZIP. Bản nguồn người dùng được giữ nguyên.
