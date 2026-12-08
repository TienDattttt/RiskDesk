# RiskDesk PWA HTTPS Staging — 08/12/2026

Giao diện mobile đã có bản chỉnh theo mẫu v4 ngày09/12: xem [kết quả đối chiếu và link Preview mới](pwa-mobile-visual-review.md). Phần dưới ghi lại đợt triển khai ban đầu.

## Link thực tế

- Frontend Preview: https://riskdesk-7ybbeunza-pth-aimy04s-projects.vercel.app/
- Hướng dẫn cài: https://riskdesk-7ybbeunza-pth-aimy04s-projects.vercel.app/#/install
- Backend Staging: https://idol-convicted-define-blogs.trycloudflare.com
- Health: backend `/ready` trả 200, SQL/Redis/mô hình VN và US đều OK.
- Frontend deploy từ `6a66934307ab12924f81940a0a3d3003304eb117`; mã ứng dụng/auth là `a634e03`, các commit sau chỉ bổ sung triển khai/kiểm thử. Không thay giao diện/thuật toán.
- Chỉ URL Preview trên được mở công khai bằng exception theo URL. Không tắt bảo vệ toàn project, không đổi domain Production.

## Cách ly đã kiểm chứng

| Thành phần | Cấu hình Staging |
|---|---|
| Checkout / Compose | `/home/ubuntu/riskdesk-staging-20261208`, project `riskdesk-pwa-stage` |
| SQL | DB `riskdesk_pwa_stage_20261208`; app login `riskdesk_pwa_app_20261208`; migrator riêng |
| Quyền SQL app | Reader/writer trên DB Staging; không DDL, db_owner, sysadmin, không truy cập DB người dùng khác |
| Dữ liệu | Nạp snapshot phát hành: 693 doanh nghiệp, 9.895 dòng đặc trưng, 8.984 điểm; không sao chép tài khoản/dữ liệu riêng Production |
| Redis / JWT / storage | Mật khẩu, JWT, volume Redis, mô hình, báo cáo và email riêng |
| Mạng | API/worker không truy cập trực tiếp IP private SQL/Redis/API Production. Gateway chỉ chuyển TCP tới SQL1433 |
| SMTP | Private capture, không chuyển email thật; người dùng đã đồng ý giữ chế độ này |
| HTTPS | Cloudflare Quick Tunnel riêng; API host chỉ bind `127.0.0.1:18001`; không sửa Caddy Production |
| CORS | Chỉ cho phép đúng origin Preview trên; origin Production và origin lạ bị từ chối |

Chia sẻ máy chủ và SQL engine, không phải cách ly vật lý. Giới hạn DB data512MB/log256MB, MAXDOP1, CPU/RAM container; API chỉ xử lý1 request đồng thời, tối đa120 request/phút. Sau smoke test còn khoảng888MB RAM available; chỉ phù hợp thử nghiệm nhỏ. Không tạo tài nguyên trả phí mới.

Ảnh/chữ `stage: production` trong registry mô hình chỉ là trạng thái mô hình đang hoạt động **bên trong DB Staging**, không phải môi trường Production.

## Kết quả kiểm thử

| Kiểm tra | Kết quả / giới hạn |
|---|---|
| Frontend | 50/50 unit test; TypeScript, build, PWA build gate đạt |
| HTTPS API | 55 bước đạt: tổng quan khách; khách401; đăng ký analyst; viewer/analyst dùng nghiệp vụ; admin riêng; member403 tại admin |
| Vượt quyền | Không nhận role admin từ đăng ký; không đọc/xóa watchlist, rule, assessment của tài khoản khác |
| Nghiệp vụ | Hồ sơ/5 API biểu đồ công ty, tạo theo dõi/rule, dự báo VN/US, lịch sử US đạt |
| Báo cáo | Tạo/tải PDF89.952byte, header PDF hợp lệ, xóa thành công; tài khoản khác tải bị404 |
| Tài khoản | Đăng nhập, reset token gửi vào SMTP capture, reset một lần, vô hiệu token cũ, logout/revocation đạt |
| Worker | Celery Staging trả pong qua Redis riêng; chưa kiểm thử toàn bộ tác vụ nền |
| HTTPS PWA | Manifest standalone, icon PNG, SW đúng MIME/cache header; 55 tài nguyên precache HTTP200; bundle chứa API Staging, không chứa API Production |
| WebKit | Mô phỏng iPhone375/390/430 CSSpx: giới thiệu → bắt đầu → tổng quan dữ liệu thật; gate khách; form login/register/forgot; trang cài; không tràn ngang; không lỗi JS; shell offline mở được |
| Cache | WebKit xác minh55 tài nguyên tĩnh, không cache API hoặc dữ liệu tài khoản |
| Production | Sáu container giữ nguyên ID/start/image/config/mount fingerprints; API ready200; local main vẫn `5f45b2b` và sạch |

Các tài khoản smoke test `pwa-smoke-*` / `pwa-report-*` trên Staging đã vô hiệu hóa. Người thử tự đăng ký tài khoản mới; tài khoản Production không được sao chép sang Staging.

CI bằng chứng:
- Preview deployment: https://github.com/TienDattttt/RiskDesk/actions/runs/48104482630
- Public Preview + WebKit: https://github.com/TienDattttt/RiskDesk/actions/runs/48106296045
- Bộ CI integration đầy đủ **chưa đạt**: registry Microsoft không còn image SQL digest đã pin `4525e3ef…`, lỗi trước khi chạy integration. Không sửa dependency/Production ngoài phạm vi để né lỗi. Smoke trên hạ tầng Staging thật nêu trên đã chạy độc lập.

## Cài trên iPhone và nghiệm thu thiết bị thật

Mở link Preview bằng **Safari → Chia sẻ → Thêm vào màn hình chính → Thêm → mở biểu tượng RiskDesk**. Bật “Mở dưới dạng ứng dụng” nếu iOS có lựa chọn này. Cần Wi-Fi hoặc dữ liệu di động cho đăng nhập, dữ liệu mới và nghiệp vụ; offline chỉ mở shell đã tải.

Chưa có iPhone thật để xác minh thao tác cài hoặc standalone iOS. Người thử cần kiểm tra:

1. Biểu tượng/tên app, mở cửa sổ riêng, intro lần đầu và nút Bắt đầu.
2. Safe area/notch/home indicator, dọc/ngang, bàn phím, cỡ chữ lớn, sáng/tối trên thiết bị đang dùng.
3. Đăng ký/đăng nhập, chuyển trang, theo dõi đổi trạng thái, biểu đồ chạm/tooltip, xem/tải PDF.
4. Đóng app hoàn toàn rồi mở lại: phiên đăng nhập, điều hướng và cập nhật SW.
5. Mất mạng rồi có mạng lại: shell mở, không hiển thị dữ liệu tài khoản từ cache.

Không tuyên bố tương thích mọi phiên bản iOS. WebKit mô phỏng không thay cho nghiệm thu Safari/PWA trên iPhone thật. Email thật, mọi biểu đồ/mọi tác vụ nền và kiểm tải nhiều người chưa được nghiệm thu đầy đủ. Không chạy beat/schedule định kỳ Staging để tránh tải nền trên máy chủ chung.

## Vận hành và đường quay lại

- HTTPS backend miễn phí là URL tạm, có thể đổi khi tunnel khởi động lại, không có SLA. Khi đổi phải cập nhật Preview API build và build/deploy lại Preview; không sửa API Production.
- CORS/API public URL hiện được lưu trong `.env.stage`600 ở server; không commit secret. SMTP capture chỉ đọc qua SSH/volume riêng, không có inbox công khai.
- Nếu dừng thử nghiệm: tại checkout Staging, chạy `docker compose --env-file .env.stage -f compose.yaml -p riskdesk-pwa-stage stop` trong `deploy/staging`. Không dùng `down -v`, không xóa DB, không thao tác project `riskdesk-prod`.
- Preview có thể gỡ riêng trên Vercel; không promote, không dùng `--prod`.
- Không merge/push main. Không ghi đè checkout, image tag, cấu hình, dữ liệu hoặc tài khoản Production. Backup trước PWA và tag rollback cũ vẫn giữ nguyên.
- Muốn link backend ổn định lâu dài: cấu hình named tunnel/domain Staging riêng sau khi có tài khoản/domain phù hợp; không tự mua dịch vụ hoặc thay proxy Production.

## Cập nhật desktop công khai và sửa nhỏ PWA09/12

Preview hiện tại: https://riskdesk-ilybq19vy-pth-aimy04s-projects.vercel.app/ — [phạm vi và kiểm thử](public-desktop-pwa-ui-2026-12-09.md). Preview này dùng rewrite frontend không cache tới Staging hiện có; không cần thay CORS/backend. Các URL trước vẫn được giữ để đối chiếu/quay lại.

## Cập nhật căn chỉnh tài khoản PWA09/12

Preview mới nhất: https://riskdesk-6ds7asdvn-pth-aimy04s-projects.vercel.app/ — [thay đổi và18 nhóm kiểm tra](pwa-account-ui-2026-12-09.md). Chỉ căn chỉnh hộp thoại tài khoản trên mobile; desktop sau đăng nhập giữ nguyên.

## Chuẩn hóa UI/UX cho người dùng cuối09/12

Preview mới nhất: https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app/ — [thay đổi,32 nhóm kiểm tra và giới hạn nghiệm thu](product-ui-readiness-2026-12-09.md). Giữ design system, chức năng, dữ liệu và phân quyền; không có thay đổi backend hoặc Production.

## Final UAT & Release Readiness09/12

Preview bàn giao đã kiểm tra: https://riskdesk-mmpog6qzs-pth-aimy04s-projects.vercel.app/ . Mã sản phẩm giữ nguyên bản đóng băng; link `6fcpagwz7` đã cài vẫn hoạt động, là địa chỉ E2E nghiệp vụ và link email Staging hiện tại.

[Báo cáo UAT và bằng chứng](final-uat-readiness-2026-12-09.md): 119 kiểm tra API + 6 tệp báo cáo, 5 kịch bản nghiệp vụ thật, WebKit/Chromium ba nhóm quyền; [CI cuối đạt](https://github.com/TienDattttt/RiskDesk/actions/runs/48178092377) tại `df31c21`: 63 frontend, 429 backend, 12 nghiên cứu, 5 browser E2E, không skip/flaky.

**NO-GO Production**: còn email thật, nghiệm thu iPhone, diễn tập cập nhật/rollback tại cùng địa chỉ Staging và điều kiện vận hành trước phát hành. [Phương án email miễn phí chờ duyệt](staging-email-approval-2026-12-09.md); [checklist iPhone và kế hoạch phát hành/khôi phục](production-release-plan-2026-12-09.md). Không merge main, deploy Production, thay SQL Server Production hoặc dùng SMTP Production trong đợt này.
