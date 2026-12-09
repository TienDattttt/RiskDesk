# Kế hoạch phát hành RiskDesk — chưa thực hiện

Chỉ được áp dụng sau phê duyệt riêng. Không merge main, triển khai, sao lưu/khôi phục hay thay đổi cấu hình Production trong đợt UAT này.

## Điều kiện mở phát hành

- Khóa phiên bản frontend, backend và checksum artifact hai mô hình; lưu image/tag cũ và cấu hình cũ trong kho bảo mật.
- Riêng image SQL đang chạy: chuẩn bị bản lưu image hoặc nguồn khôi phục đã xác minh sau khi được phép. Registry đã không còn manifest cũ của môi trường test, nên chỉ ghi lại tag/digest không đủ bảo đảm khôi phục máy mới. Không thay image hoặc nâng cấp SQL Server Production trong đợt phát hành ứng dụng này.
- CI đầy đủ đạt, không bỏ qua test; hoàn thành UAT API/database thật và kiểm tra quyền sở hữu dữ liệu. Hoàn thành nghiệm thu iPhone thật và email thật hoặc chủ dự án chấp nhận rõ giới hạn email.
- Xác nhận domain/API HTTPS vận hành ổn định, CORS đúng origin, giới hạn tài nguyên, cảnh báo vận hành và người chịu trách nhiệm rollback. Tunnel miễn phí tạm thời hiện tại chỉ phục vụ thử nghiệm.
- Kiểm tra tương thích đồng thời frontend cũ/mới với backend mới; đặc biệt quyền viewer cũ, phiên đăng nhập, liên kết đặt lại mật khẩu và báo cáo.

## Trình tự đề xuất

| Bước | Việc thực hiện sau phê duyệt | Điều kiện qua bước |
|---|---|---|
| 1. Điểm khôi phục | Sao lưu SQL đầy đủ với CHECKSUM, lưu bản sao ngoài máy chủ và cấu hình/bí mật theo chính sách bảo mật. Sao lưu artifact mô hình và file báo cáo theo mốc nhất quán. Giữ manifest triển khai cũ. | Khôi phục thử sang DB cách ly và kiểm tra số lượng bản ghi, tài khoản, khóa ngoại; chỉ kiểm tra checksum file chưa đủ. |
| 2. Đối chiếu schema | Đọc revision DB thực tế, đối chiếu Alembic head; rà soát từng migration còn thiếu. | Diff `main...codex/mobile-pwa` tại `backend/alembic` hiện không có thay đổi. Không cần migration chỉ để đổi chính sách role; chưa xác minh revision DB Production thực tế. |
| 3. Bảo toàn tài khoản | Giữ mã `viewer`, `analyst`, `admin` và các bản ghi hiện có. Backend mới coi viewer/analyst là Thành viên; đăng ký mới là analyst; chỉ admin hiện có được quyền quản trị. | Kiểm tra viewer/analyst cũ, admin, tài khoản khóa, phiên cũ, dữ liệu cá nhân; không reseed tài khoản hoặc nhập lại release data. |
| 4. Backend | Triển khai image ứng viên bằng cơ chế rollback rõ ràng, dùng bí mật và DB Production đã duyệt. Giữ mô hình/artifact/thuật toán hiện tại. | Health/readiness, VN/US inference, quyền sở hữu watchlist/report/assessment, admin và lỗi đăng nhập đạt; không chạy batch scoring hoặc tác vụ định kỳ ngoài lịch đã duyệt. |
| 5. Frontend | Phát hành đúng build đã nghiệm thu, cấu hình API Production đúng origin; xác nhận link trong email về domain vận hành. | Public dashboard, login, theo dõi, cảnh báo, báo cáo; desktop và iPhone đạt. Không dùng API/SMTP/tài khoản Staging. |
| 6. PWA và quan sát | Mở bằng Safari và biểu tượng cũ đã cài; kiểm tra worker chờ cập nhật, cảnh báo nội dung chưa lưu, cập nhật có đồng ý, không lưu API riêng vào cache. | Không vòng lặp tải lại, không trắng trang, không trộn dữ liệu người dùng; theo dõi lỗi, độ trễ, CPU/RAM/SQL và email trước khi kết thúc cửa sổ phát hành. |

Không tự chạy `release-init`, reset/reseed database hoặc downgrade schema trong Production. Nếu phát sinh migration, ưu tiên bổ sung tương thích ngược và kiểm thử trên bản khôi phục; trình duyệt lại phạm vi trước khi thực hiện.

## Rollback

- Dừng phát hành nếu có truy cập chéo dữ liệu/vượt quyền, sai mô hình/kết quả, lỗi đăng nhập diện rộng, lỗi nghiệp vụ trọng yếu hoặc vượt tài nguyên máy chủ. Mốc độ trễ/tỷ lệ lỗi cụ thể cần chủ dự án chốt theo tải thực tế; chưa có bằng chứng kiểm tải nhiều người.
- Frontend: chuyển lại deployment đã lưu trước, rồi chuyển backend về image/cấu hình trước phát hành; sau đó chạy readiness và smoke nghiệp vụ. Thứ tự này tránh frontend mới gọi endpoint công khai chưa có ở backend cũ. Không dùng tag di động `latest` làm điểm khôi phục.
- Quyền mới cho viewer nằm ở backend, nên rollback backend sẽ khôi phục chính sách cũ; UI đi cùng phải phù hợp. Giữ nguyên mã role giúp không phải đổi ngược dữ liệu tài khoản.
- PWA đã cài có thể vẫn dùng tài nguyên phiên bản trước trong một khoảng thời gian. Cần backend tương thích ngược và xác minh cập nhật worker; không coi đổi deployment là đã đổi mọi thiết bị ngay lập tức.
- Nếu quay về frontend legacy chưa có PWA, cần chuẩn bị artifact rollback có xử lý worker đã cài tại cùng origin: phục vụ worker thu hồi có kiểm soát, chỉ dọn cache `riskdesk-shell-*`, rồi xác minh app mở lại bản rollback. Chỉ trả `/sw.js` về 404 không bảo đảm worker cũ ngừng hoạt động. Phương án này phải được diễn tập trên Staging trước; chưa thực hiện hoặc triển khai worker thu hồi trong đợt UAT này.
- PWA cài từ Preview vẫn thuộc địa chỉ thử nghiệm. Khi phát hành, người nghiệm thu cần mở link Production và cài từ địa chỉ đó; không tự chuyển tài khoản/dữ liệu Staging vào Production hoặc coi icon Preview là app Production đã cập nhật.
- Nếu có ghi dữ liệu sau triển khai, không khôi phục đè database cũ một cách tự động. Ưu tiên rollback ứng dụng tương thích schema; sự cố dữ liệu cần cô lập ghi, đối soát phần phát sinh và phê duyệt phương án khôi phục riêng để tránh mất dữ liệu mới.
- Lưu thời điểm, người thực hiện, image/commit/schema trước và sau, kết quả kiểm tra và quyết định mở lại. Chưa đo RTO/RPO; chỉ chốt sau diễn tập khôi phục.

## Checklist iPhone thật

1. Safari → link Preview → Chia sẻ → Thêm vào màn hình chính → mở biểu tượng RiskDesk; kiểm tra tên/icon/cửa sổ riêng.
2. Khách xem Tổng quan; chức năng cần tài khoản yêu cầu đăng nhập. Thử Thành viên và Quản trị viên bằng tài khoản Staging được cấp riêng.
3. Đăng ký/đăng nhập, theo dõi đổi trạng thái, tra cứu, biểu đồ chạm, VN/US với giới hạn mô hình được hiển thị đúng.
4. Cảnh báo, tải/mở PDF và Excel; không nhìn thấy dữ liệu riêng của tài khoản khác.
5. Dọc/ngang, sáng/tối, bàn phím, cỡ chữ lớn, vùng notch/home indicator; ô tìm kiếm và nút không tràn.
6. Trong Safari có hướng dẫn cài khi phù hợp; trong app từ màn hình chính không còn lời nhắc cài và không có khoảng trống thừa.
7. Đóng/mở app, đăng xuất rồi quay lại, mất mạng/có mạng lại; không hiển thị thành công giả khi chưa lưu.
8. Cập nhật từ phiên bản đã cài trước, chọn Để sau/Cập nhật, xác nhận cảnh báo nội dung chưa lưu. Thử email thật sau khi nguồn gửi được duyệt.

WebKit giả lập và unit test không thay thế các bước trên. Không tuyên bố hỗ trợ mọi iOS hoặc độ dài/pixel cố định trên mọi iPhone.

Để nghiệm thu bước cập nhật trên iPhone trước Production, cần một địa chỉ Staging ổn định trỏ lần lượt tới hai build được kiểm soát. Chuyển sang một URL Preview khác là đổi origin, không phải cập nhật app đã cài. Hiện đã diễn tập worker/UI thật trên bản sao cục bộ bằng Chromium; chưa triển khai phép thử hai phiên bản tại cùng địa chỉ HTTPS trên iPhone.
