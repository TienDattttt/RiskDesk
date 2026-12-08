# RiskDesk mobile PWA — thiết kế đã duyệt

## Mục tiêu

Triển khai React/FastAPI thật theo bản mẫu v4: icon RiskDesk, Safari → Chia sẻ → Thêm vào màn hình chính → mở cửa sổ ứng dụng. Giữ toàn bộ chức năng, biểu đồ và dữ liệu thật; không đưa công cụ duyệt, dữ liệu DEMO hoặc iframe biểu đồ của prototype vào sản phẩm.

## Trải nghiệm và quyền

- Khách chỉ xem tổng quan công khai; chọn trang/chức năng khác phải đăng nhập. Không công khai cảnh báo, danh sách, tài khoản hoặc báo cáo cá nhân.
- Đăng ký mở tạo thành viên; thành viên có quyền chuyên viên hiện tại, admin có thêm quản trị.
- Giữ các giá trị role trong DB để không cần migration phá vỡ khả năng rollback; `viewer` cũ được xử lý là thành viên, tài khoản mới nhận `analyst`, cả hai hiển thị Thành viên. Admin vẫn riêng biệt.
- Web vào tổng quan. Mobile lần đầu có giới thiệu rồi Bắt đầu; đăng nhập quay lại đích nội bộ đã chọn, không cho chuyển hướng ra ngoài.
- Thanh điều hướng dưới trên mobile; More hiển thị các chức năng còn lại. Tái sử dụng màn hình, form và chart hiện tại; safe areas và nội dung cuộn được.
- Nút theo dõi suy ra từ danh sách trên API; thêm/bỏ thành công cập nhật ngay và giữ trạng thái khi tải lại.
- Tên 18 chỉ tiêu US lấy từ contract, có giải thích EBIT/EBITDA; màu rủi ro tối dùng palette FE hiện có.

## PWA và dữ liệu

Manifest, icon opaque 180/192/512, apple-touch-icon, standalone, start URL và màu theme. Service worker chỉ lưu shell/assets đã build; không lưu API, token, phản hồi cá nhân hoặc request có Authorization. Ngoại tuyến chỉ có shell và thông báo rõ; không giả thành công thao tác mạng. Bản cập nhật chờ người dùng chọn, cảnh báo biểu mẫu chưa lưu trước khi reload.

## Phương án đã chọn

PWA tận dụng React/FastAPI; không dùng React Native hoặc wrapper native. Icon giữ nét biểu đồ và xanh hiện có. Không tích hợp Web Push trong đợt này: hộp cảnh báo thật vẫn dùng API, push cần subscription/backend riêng và quyền hệ thống.

## An toàn và đầu ra

Mốc gốc `5f45b2b`, tag `riskdesk-before-pwa-2026-12-08`; nhánh `codex/mobile-pwa` trong worktree riêng. Giữ main/cổng 8080, thử với project/database/volumes/image tag riêng. Chỉ phát hành bản thử HTTPS; không merge main hoặc chạy migration trên dữ liệu đang dùng. Cần xác minh quyền truy cập hạ tầng trước khi công bố URL. Có hướng dẫn quay lại code và khôi phục dữ liệu độc lập.
