# Final UAT & Release Readiness — 09/12/2026

**NO-GO Production ở thời điểm lập báo cáo.** Email thật và nghiệm thu iPhone thật chưa hoàn tất; CI tổng hợp cần được chốt bằng kết quả chạy. Không merge main hoặc triển khai Production.

Preview giữ nguyên bản giao diện đã đóng băng: https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app/ . Không tạo build sản phẩm mới chỉ để đổi URL; thay đổi đợt này nằm ở kiểm thử, tài liệu và cấu hình link email Staging.

## Bằng chứng đã có

| Hạng mục | Kết quả đã xác minh | Giới hạn |
|---|---|---|
| Cách ly | SQL login chỉ đọc/ghi DB Staging, không sysadmin/db_owner/DDL hoặc quyền vào DB khác; Redis riêng; chặn kết nối trực tiếp mạng riêng Production; SMTP thu thử | SQL engine và máy chủ vật lý vẫn dùng chung; đây không phải cách ly tài nguyên tuyệt đối |
| UAT HTTPS thật | **119 kiểm tra API + 6 tải báo cáo** đạt, dữ liệu báo cáo đối chiếu bản ghi DB thật | Harness `deploy/staging/final_uat.py`, tái sử dụng `smoke_test.py`; không dùng mock phản hồi |
| Tài khoản/phiên | Đăng ký mặc định analyst, payload tự xin admin bị từ chối; đăng nhập ba mã role; đổi mật khẩu, vô hiệu phiên cũ, token dùng lại bị từ chối, logout có thu hồi phiên | Kiểm thử trên tài khoản tổng hợp Staging, không dùng tài khoản Production |
| Quyền riêng tư | Thành viên bị chặn admin; khách bị chặn API riêng; chặn đọc/xóa dữ liệu khác chủ đối với watchlist, rule, saved view, US assessment, report | Không xem quyền admin là quyền tải mọi báo cáo cá nhân |
| Tra cứu/phân tích | Tìm FPT, hồ sơ, lịch sử, phân tích điểm, chỉ tiêu, doanh nghiệp tương đồng; portfolio, bộ lọc và saved view qua API thật | Không chứng minh độ chính xác kinh tế của mọi dữ liệu bằng một lượt UAT |
| Dự báo | VN/US chạy mô hình thật cho viewer và analyst, kiểm tra assessment riêng từng chủ | Đầu vào VN trong smoke là mẫu tỷ số hợp lệ tổng hợp; CI riêng đối chiếu dữ liệu release thật, không chạy batch lại trên Staging dùng chung máy chủ |
| Theo dõi/cảnh báo | Tạo/xóa danh mục, thêm trùng bị chặn, tạo/xóa/sửa rule và kiểm tra chủ sở hữu | Chưa chạy beat định kỳ Staging. Sinh bốn loại sự kiện và replay được kiểm tra bằng worker/SQL thật trong stack CI dùng một lần |
| Báo cáo | Mỗi mã viewer/analyst tạo PDF doanh nghiệp, Excel watchlist, Excel screening; kiểm tra chữ ký file, no-store, DB owner và từ chối tải/xóa chéo chủ | Thao tác mở/chia sẻ file trên iPhone thật còn cần nghiệm thu |
| Email thu thử | Link đặt lại mật khẩu được dùng một lần; sau đổi cấu hình đã kiểm tra link về đúng Preview hiện tại và token hết hạn bị từ chối | **Chưa gửi tới hộp thư thật**. [Phương án miễn phí chờ duyệt](staging-email-approval-2026-12-09.md) |
| WebKit thật | **46 kiểm tra đạt**, đăng ký/đăng nhập qua UI, 6 route khách và 13 route Thành viên trên desktop/mobile, manifest/icon, thu hồi phiên, shell offline với 57 tài nguyên tĩnh, không cache API; không lỗi JS/HTTP máy chủ | Standalone được mô phỏng bằng cờ trình duyệt, không phải cài đặt trên iPhone thật; lượt này không dùng mock API |
| Giao diện viewer/admin thật | **24 kiểm tra Chromium đạt** trên desktop/mobile, đăng nhập thật, 6 route mỗi mã role, chặn Thành viên vào quản trị, 3 phần quản trị tải dữ liệu thật; API admin trả đúng 200/403 | Chromium mô phỏng viewport iPhone không thay thế WebKit hoặc iPhone thật. Hai fixture đã được xác minh is_active=0 sau khi chạy |
| Cập nhật worker thật | Trên bản sao cục bộ của tài nguyên Preview: UI báo phiên bản mới, hủy cập nhật giữ nguyên dữ liệu nhập, đồng ý kích hoạt/tải lại, xóa cache cũ, shell offline mở sau cập nhật; 57 tài nguyên tĩnh, không cache API | Chromium thật, hai phiên bản cache kiểm thử tại localhost; không triển khai build mới và chưa kiểm tra vòng đời ứng dụng trên iPhone thật |
| An toàn Production | Sáu container có ID/start/image/config/mount fingerprints không đổi trước/sau UAT và sau cập nhật URL Staging; main checkout sạch tại `5f45b2b` | Không khẳng định database Production bất biến trong khi hệ thống vẫn phục vụ người dùng; không có thao tác ghi dữ liệu Production từ đợt UAT này |

Bằng chứng đã rút gọn: [API/DB UAT](evidence/final-uat-api-2026-12-09.json), [WebKit](evidence/final-uat-webkit-2026-12-09.json), [viewer/admin thật](evidence/final-uat-roles-2026-12-09.json). [Workflow WebKit đạt](https://github.com/TienDattttt/RiskDesk/actions/runs/48164304605), artifact `16220512041`, nguồn `1b4efcd`. Bản thô chỉ lưu trong thư mục bằng chứng riêng, không chứa mật khẩu hoặc bearer token; ba tài khoản smoke đã bị vô hiệu hóa sau lượt chạy. Tài khoản browser được thu hồi phiên, sau đó vô hiệu hóa riêng theo địa chỉ fixture chính xác.

[Diễn tập cập nhật worker thật](evidence/final-uat-worker-update-2026-12-09.json); harness `deploy/staging/check_worker_update.mjs`. Frontend gate tại nguồn `1a3e3e6`: 63 test đạt, không skip, build TypeScript/Vite/PWA đạt, 57 tài nguyên tĩnh hợp lệ. [CI tổng hợp](https://github.com/TienDattttt/RiskDesk/actions/runs/48164894052) vẫn chờ kết quả integration tại thời điểm ghi nhận này.

| Nhóm quyền | Công khai | Nghiệp vụ cá nhân | Quản trị hệ thống |
|---|---|---|---|
| Người dùng chưa đăng nhập | Tổng quan và biểu mẫu tài khoản | Yêu cầu đăng nhập | Yêu cầu đăng nhập |
| Thành viên (`viewer`/`analyst`) | Có | Có, theo quyền sở hữu/phân công hiện có | Từ chối |
| Quản trị viên (`admin`) | Có | Có, vẫn giữ ràng buộc dữ liệu cá nhân | Có |

## CI SQL và phạm vi chỉnh sửa

- Digest SQL cũ trả `MANIFEST_UNKNOWN`. Pin manifest OCI còn tải được của SQL Server 2022 tại `backend/tests/docker-compose.real-data.yml:6`; không dùng config digest từ catalog thay cho manifest.
- Chỉ thay image của stack integration dùng một lần; không pull/restart/thay phiên bản SQL Server Production.
- Khi qua được bước hạ tầng, phát hiện hai kỳ vọng gán việc còn theo quyền viewer cũ. Đã kiểm tra service và đổi test để viewer được nhận việc như Thành viên; vẫn giữ ca từ chối người nhận không tồn tại và mọi kiểm tra chủ sở hữu.
- Thêm ca gọi Tổng quan công khai thật vào gate bao phủ endpoint; không xóa endpoint khỏi yêu cầu bao phủ.
- Full regression sau đó chỉ ra một kỳ vọng batch còn theo quyền viewer cũ và mười lỗi thiếu source file trong container runner. Đã cho runner đọc đúng các file cấu hình/example cần kiểm tra ở chế độ read-only, không mount bí mật hay Docker socket; batch được kiểm tra bằng payload hợp lệ cùng ca từ chối batch rỗng.
- Mã sản phẩm `frontend/src`, `backend/app`, `backend/alembic` không thay đổi so với điểm đóng băng Product UI. Backend Staging image `a634e03` có cùng mã ứng dụng/Alembic với đầu nhánh ở đợt này.

## Mục còn phải chốt

1. Kết quả cuối CI đầy đủ, zero skip; không coi frontend build đạt là toàn hệ thống đạt.
2. WebKit 46 kiểm tra và diễn tập cập nhật worker/UI thật trên bản sao cục bộ đã đạt; còn diễn tập cập nhật trên iPhone đã cài. API của bản sao chỉ chuyển tiếp GET thật, không giả lập hoặc phát sinh thao tác ghi.
3. Các tình huống phiên và quyền trên iPhone thật; browser admin với dữ liệu thật đã đạt 24 kiểm tra cùng viewer, không còn chỉ dựa vào UI matrix mock vòng trước.
4. Chủ dự án duyệt nguồn gửi riêng, thiết lập bí mật an toàn và xác nhận nhận thư thật. Giữ SMTP thu thử khi chưa được duyệt.
5. Nghiệm thu iPhone, chốt API/domain vận hành, diễn tập khôi phục, lịch phát hành và ngưỡng rollback.

[Checklist iPhone và kế hoạch tích hợp/backup/rollback](production-release-plan-2026-12-09.md). Các bước Production trong tài liệu là kế hoạch, chưa được thực hiện. Chỉ đề xuất GO sau khi các điều kiện bắt buộc được nghiệm thu và chủ dự án phê duyệt phát hành riêng.
