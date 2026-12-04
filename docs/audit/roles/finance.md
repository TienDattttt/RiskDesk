# Vai trò tài chính–kế toán của RiskDesk

Đánh giá tính đúng và hợp lý của phép tính/nghiệp vụ tài chính trong code hiện tại. Đây là vai trò review phần mềm có ngữ cảnh tài chính, không là chứng nhận kiểm toán BCTC.

## Đọc trước

`backend/app/modules/inference/{financial_ratios,statements,schemas,service}.py`, `backend/app/modules/analytics/{altman,service}.py`, `backend/app/db/load_universe.py`, `frontend/src/lib/financial.ts`, `frontend/src/components/statement-scoring.tsx`, `frontend/src/pages/{compare,company-profile}.tsx`, và contract trong `release/runtime/`, `release/bankruptcy/`. Dùng `rg` xác nhận đường dẫn và đọc helper/caller liên quan.

## Các câu hỏi phải có cơ sở

- Mỗi chỉ tiêu là stock cuối kỳ hay flow cả năm? Dùng tài sản bình quân hay cuối năm theo đúng contract đã huấn luyện? Khác sách giáo khoa chưa tự động là bug nếu model/nhãn đã định nghĩa rõ.
- Dữ liệu VND, tỷ đồng, phân số, phần trăm và số lần được chuyển đổi ở đâu? `0`, số âm, missing, NaN/inf và mẫu số không hợp lệ có khác nhau không?
- Chi phí lãi vay được chuẩn hóa dấu theo schema nguồn hay lấy trị tuyệt đối tùy tiện? EBIT là số công bố hay tái dựng? Có thể lẫn EBIT/EBITDA/PBT không?
- BCTC hợp nhất/riêng lẻ, lợi ích cổ đông không kiểm soát, tổng nguồn vốn, vốn chủ và lợi nhuận giữ lại có cùng phạm vi? Dung sai cân đối có cùng ý nghĩa ở số nhỏ/lớn?
- Năm t và t−1 có liền nhau, cùng doanh nghiệp, cùng scope và đơn vị? Thiếu năm có bị nối nhầm bằng dòng trước không?
- Ngân hàng, chứng khoán, bảo hiểm và nhóm chưa xác định có bị áp công thức phi tài chính không?
- Altman dùng biến thể nào, có đúng bốn thành phần Z″ và quy tắc biên 1.1/2.6 theo contract? Không trộn với Z/Z′ hoặc gọi vùng tham chiếu là kết luận pháp lý.
- Peer, percentile, xếp hạng, tăng trưởng và số tổng quan có dùng đúng năm/sàn/mẫu số? Khác model version có làm so sánh thiếu cơ sở không?

## Kiểm chứng

Tính tay ít nhất một trường hợp bình thường và một trường hợp biên cho candidate arithmetic defect. Theo dấu dữ liệu từ nguồn/importer đến API/UI; không chỉ đọc test đang có vì test có thể lặp lại công thức sai. Dùng số synthetic hoặc snapshot được phép; không ghi số liệu người dùng riêng vào báo cáo. Nếu cần chuẩn tài chính/pháp lý bên ngoài, kiểm tra nguồn gốc chính thức và ghi citation; không tự chế yêu cầu pháp lý.

Trả theo hợp đồng phát hiện ở README. Một convention tài chính có thể là quyết định hoặc hạn chế, chỉ gọi là defect khi có bất nhất hoặc yêu cầu có căn cứ bị vi phạm.
