> Historical milestone, superseded for release approval by [current validation](final-release-validation.md). Its SHA and device flags are preserved, not promoted to final release proof.

# Final UAT & Release Readiness — 09/12/2026

**NO-GO Production.** Toàn bộ CI và UAT tự động đã đạt. Email thật, nghiệm thu iPhone và diễn tập cập nhật/rollback trên địa chỉ Staging ổn định chưa hoàn tất. Chưa merge main hoặc triển khai Production; cần phê duyệt phát hành riêng.

Preview bàn giao: https://riskdesk-mmpog6qzs-pth-aimy04s-projects.vercel.app/ — build từ nguồn `63015f9`. Pipeline tự tạo Preview khi cập nhật test frontend; mã giao diện/nghiệp vụ không đổi. Đã kiểm tra worker giống hệt bản đóng băng, manifest/icon/readiness đạt, 24 kiểm tra Chromium và 24 kiểm tra WebKit thật viewer/admin trên địa chỉ này đạt. Các commit kiểm thử sau đó không thay mã sản phẩm.

Năm kịch bản nghiệp vụ E2E và WebKit chạy trên địa chỉ nghiệm thu đã cài: https://riskdesk-6fcpagwz7-pth-aimy04s-projects.vercel.app/ . Link này tiếp tục hoạt động và vẫn là địa chỉ trong email Staging. Hai Preview dùng cùng Backend/DB Staging; chưa chuyển tài khoản hoặc dữ liệu sang Production.

## Bằng chứng đã có

| Hạng mục | Kết quả đã xác minh | Giới hạn |
|---|---|---|
| Cách ly | SQL login chỉ đọc/ghi DB Staging, không sysadmin/db_owner/DDL hoặc quyền vào DB khác; Redis riêng; chặn kết nối trực tiếp mạng riêng Production; SMTP thu thử | SQL engine và máy chủ vật lý vẫn dùng chung; đây không phải cách ly tài nguyên tuyệt đối |
| CI cuối | **63 frontend + build/PWA; 429 backend; 12 nghiên cứu; 5 E2E trình duyệt đạt**, không lỗi/skip/flaky | [Run 48178092377](https://github.com/TienDattttt/RiskDesk/actions/runs/48178092377), nguồn `df31c21`; SQL thật trong stack CI dùng một lần, không phải SQL Production |
| UAT HTTPS thật | **119 kiểm tra API + 6 tải báo cáo** đạt, dữ liệu báo cáo đối chiếu bản ghi DB thật | Harness `deploy/staging/final_uat.py`, tái sử dụng `smoke_test.py`; không dùng mock phản hồi |
| E2E nghiệp vụ Staging | **5/5 kịch bản đạt**, 0 lỗi/skip/flaky: mời/kích hoạt/vô hiệu hóa tài khoản; VN/theo dõi/báo cáo; US đơn lẻ/CSV/PDF; tách tài khoản/bản nháp/quên mật khẩu/đổi mật khẩu; dashboard/tra cứu FPT | Chạy tuần tự, cách 65 giây giữa các kịch bản để giữ giới hạn Staging 120 request/phút; không tự retry thao tác ghi |
| Tài khoản/phiên | Đăng ký mặc định analyst, payload tự xin admin bị từ chối; đăng nhập ba mã role; đổi mật khẩu, vô hiệu phiên cũ, token dùng lại bị từ chối, logout có thu hồi phiên | Kiểm thử trên tài khoản tổng hợp Staging, không dùng tài khoản Production |
| Quyền riêng tư | Thành viên bị chặn admin; khách bị chặn API riêng; chặn đọc/xóa dữ liệu khác chủ đối với watchlist, rule, saved view, US assessment, report | Không xem quyền admin là quyền tải mọi báo cáo cá nhân |
| Tra cứu/phân tích | Tìm FPT, hồ sơ, lịch sử, phân tích điểm, chỉ tiêu, doanh nghiệp tương đồng; portfolio, bộ lọc và saved view qua API thật | Không chứng minh độ chính xác kinh tế của mọi dữ liệu bằng một lượt UAT |
| Dự báo | VN/US chạy mô hình thật cho viewer và analyst, kiểm tra assessment riêng từng chủ | Đầu vào VN trong smoke là mẫu tỷ số hợp lệ tổng hợp; CI riêng đối chiếu dữ liệu release thật, không chạy batch lại trên Staging dùng chung máy chủ |
| Theo dõi/cảnh báo | Tạo/xóa danh mục, thêm trùng bị chặn, tạo/xóa/sửa rule và kiểm tra chủ sở hữu | Chưa chạy beat định kỳ Staging. Sinh bốn loại sự kiện và replay được kiểm tra bằng worker/SQL thật trong stack CI dùng một lần |
| Báo cáo | Mỗi mã viewer/analyst tạo PDF doanh nghiệp, Excel watchlist, Excel screening; kiểm tra chữ ký file, no-store, DB owner và từ chối tải/xóa chéo chủ | Thao tác mở/chia sẻ file trên iPhone thật còn cần nghiệm thu |
| Email thu thử | Link đặt lại mật khẩu được dùng một lần; sau đổi cấu hình đã kiểm tra link về đúng Preview hiện tại và token hết hạn bị từ chối | **Chưa gửi tới hộp thư thật**. [Phương án miễn phí chờ duyệt](staging-email-approval-2026-12-09.md) |
| WebKit thật | **46 kiểm tra đạt**, đăng ký/đăng nhập qua UI, 6 route khách và 13 route Thành viên trên desktop/mobile, manifest/icon, thu hồi phiên, shell offline với 57 tài nguyên tĩnh, không cache API; không lỗi JS/HTTP máy chủ | Standalone được mô phỏng bằng cờ trình duyệt, không phải cài đặt trên iPhone thật; lượt này không dùng mock API |
| Giao diện viewer/admin thật | **24 kiểm tra Chromium đạt** trên desktop/mobile, đăng nhập thật, 6 route mỗi mã role, chặn Thành viên vào quản trị, 3 phần quản trị tải dữ liệu thật; API admin trả đúng 200/403 | Chromium mô phỏng viewport iPhone không thay thế WebKit hoặc iPhone thật. Hai fixture đã được xác minh is_active=0 sau khi chạy |
| Preview mới | **24 kiểm tra Chromium + 24 kiểm tra WebKit viewer/admin đạt** ngay trên `mmpog6qzs`; đăng nhập thật chứng minh kết nối Backend Staging, các phần quản trị/Member và layout desktop/mobile đạt | WebKit bổ sung chạy trên Windows, mô phỏng viewport iPhone; không phải Safari/iPhone vật lý. Không gộp với E2E/WebKit trên link nghiệm thu cũ; bằng chứng ghi rõ origin |
| Cập nhật worker thật | Trên bản sao cục bộ của tài nguyên Preview: UI báo phiên bản mới, hủy cập nhật giữ nguyên dữ liệu nhập, đồng ý kích hoạt/tải lại, xóa cache cũ, shell offline mở sau cập nhật; 57 tài nguyên tĩnh, không cache API | Chromium thật, hai phiên bản cache kiểm thử tại localhost; không triển khai build mới và chưa kiểm tra vòng đời ứng dụng trên iPhone thật |
| An toàn Production | Sáu container có ID/start/image/config/mount fingerprints không đổi trước/sau UAT và sau cập nhật URL Staging; main checkout sạch tại `5f45b2b` | Không khẳng định database Production bất biến trong khi hệ thống vẫn phục vụ người dùng; không có thao tác ghi dữ liệu Production từ đợt UAT này |

Bằng chứng đã rút gọn: [API/DB UAT](evidence/final-uat-api-2026-12-09.json), [WebKit](evidence/final-uat-webkit-2026-12-09.json), [viewer/admin thật](evidence/final-uat-roles-2026-12-09.json). [Workflow WebKit đạt](https://github.com/TienDattttt/RiskDesk/actions/runs/48164304605), artifact `16220512041`, nguồn `1b4efcd`. Bản thô chỉ lưu trong thư mục bằng chứng riêng, không chứa mật khẩu hoặc bearer token; ba tài khoản smoke đã bị vô hiệu hóa sau lượt chạy. Tài khoản browser được thu hồi phiên, sau đó vô hiệu hóa riêng theo địa chỉ fixture chính xác.

[Năm kịch bản nghiệp vụ thật](evidence/final-uat-business-2026-12-09.json), [an toàn/cách ly sau UAT](evidence/final-uat-safety-2026-12-09.json), [Preview mới](evidence/final-uat-latest-preview-2026-12-09.json), [24 kiểm tra trên Preview mới](evidence/final-uat-latest-preview-roles-2026-12-09.json). Bốn tài khoản của lượt E2E gộp và hai tài khoản của lượt Preview mới đã bị vô hiệu hóa; giữ lịch sử kiểm thử, không xóa dữ liệu nguồn.

[24 kiểm tra WebKit bổ sung](evidence/final-uat-latest-webkit-2026-12-09.json): hai fixture riêng cũng đã bị vô hiệu hóa. Kết hợp với WebKit khách/analyst ở trên, đã có dữ liệu kiểm thử thật cho cả Người dùng, Thành viên (`viewer`/`analyst`) và Quản trị viên.

[Diễn tập cập nhật worker thật](evidence/final-uat-worker-update-2026-12-09.json); harness `deploy/staging/check_worker_update.mjs`. [Bằng chứng CI cuối](evidence/final-uat-ci-2026-12-09.json): nguồn `df31c21`, frontend/backend/integration đều đạt, 57 tài nguyên tĩnh hợp lệ. Không dùng kết quả các lượt CI lỗi trước đó thay cho lượt đã đạt này.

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
- Đồng bộ E2E với điều hướng đăng nhập chủ động, Tổng quan công khai sau logout, nội dung người dùng hiện tại và việc không hiển thị link debug. Staging lấy token từ hộp thư thu thử riêng; CI dùng token nội bộ chỉ trong ENV=test. Không bật debug trên Staging hoặc Production.
- Chỉ bỏ qua đúng thông báo CSP chặn script thanh phản hồi `vercel.live` trên Preview trong bộ test; không sửa/nới CSP, mọi lỗi ứng dụng/HTTP máy chủ khác vẫn làm test thất bại.
- Ca lifecycle đợi tải dữ liệu xong trước khi chủ động logout để không trộn request đang chạy với bước thu hồi phiên. Vẫn kiểm tra token đã logout trả 401, và thêm gate từ chối mọi 401 bất ngờ từ trang; không bật retry để có kết quả xanh.
- Lượt chạy gộp ban đầu vượt giới hạn Staging đã nhận 429. Giữ nguyên giới hạn và chạy lại có phân nhịp; không coi đây là kiểm tải Production. Chưa nghiệm thu nhiều người đồng thời.
- Mã sản phẩm `frontend/src`, `backend/app`, `backend/alembic` không thay đổi so với điểm đóng băng Product UI. Backend Staging image `a634e03` có cùng mã ứng dụng/Alembic với đầu nhánh ở đợt này.

## Mục còn phải chốt

1. Email: duyệt nguồn gửi riêng, thiết lập bí mật an toàn và xác nhận nhận thư thật. Gmail kết nối TLS đã đạt; chưa AUTH/gửi thư. Giữ SMTP thu thử khi chưa được duyệt.
2. iPhone: thao tác cài thật, phiên khi đóng/mở, bàn phím/safe area, PDF/Excel, ba nhóm quyền; chưa coi WebKit/Chromium mô phỏng là nghiệm thu thiết bị thật.
3. Cập nhật/rollback: chuẩn bị cùng địa chỉ HTTPS Staging qua hai phiên bản để kiểm tra iPhone đã cài, cùng phương án thu hồi worker khi rollback về frontend legacy. Diễn tập worker/UI trên bản sao cục bộ đã đạt nhưng chưa thay thế bước này.
4. Vận hành: chốt API/domain ổn định, sao lưu và khôi phục thử đã được phép, lịch phát hành/ngưỡng rollback. Chưa kiểm tải nhiều người hoặc đo RTO/RPO; không dùng tunnel tạm làm hạ tầng Production.

[Checklist iPhone và kế hoạch tích hợp/backup/rollback](production-release-plan-2026-12-09.md). Các bước Production trong tài liệu là kế hoạch, chưa được thực hiện. Chỉ đề xuất GO sau khi các điều kiện bắt buộc được nghiệm thu và chủ dự án phê duyệt phát hành riêng.
