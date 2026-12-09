# Financial Distress Backend

API nghiên cứu phá sản: `GET /api/v1/bankruptcy/model-info`, `POST /api/v1/bankruptcy/predict`, dùng token của mọi vai trò đã đăng nhập. Model riêng, kiểm manifest SHA256, không thay registry kiệt quệ. Xem [contract và giới hạn](../docs/bankruptcy/README.md).

FastAPI phục vụ HTTP, SQLAlchemy và Alembic quản lý SQL Server 2022, Celery chạy tác vụ nền qua Redis. Mỗi nghiệp vụ có package riêng trong `app/modules/`. Các router nghiệp vụ có thể được đăng ký trong `app/api/router.py` khi triển khai. ORM models dùng chung `app.db.base.Base` để Alembic có thể phát hiện thay đổi schema.

## Chạy bằng Docker Compose

Dùng các lệnh ở [README gốc](../README.md) để thiết lập local hoặc production. Dockerfile cài Microsoft ODBC Driver 18 khi build. Khi chạy backend hay bộ test trực tiếp trên máy, cài ODBC Driver 18 trên máy đó.

- `GET /health` trả `200` khi API đang phục vụ.
- `GET /ready` kiểm tra SQL Server, Redis và model đang hoạt động. Nếu một thành phần không sẵn sàng, response trả `503` và trạng thái từng thành phần.
- Access log JSON và response dùng cùng `X-Request-ID`. Worker ghi log JSON qua cùng formatter.

Stack cục bộ dùng profile `mlflow` khi được yêu cầu. MLflow lưu metadata trong database `fin_distress_mlflow` và file trong volume `mlflow-data`. Trên host, dùng `MLFLOW_TRACKING_URI=http://127.0.0.1:5000`. Trên mạng Compose, dùng `http://mlflow:5000`.

## Cấu hình và model

| Biến | Ý nghĩa |
| --- | --- |
| `DATABASE_URL` | URL SQL Server theo dạng `mssql+pyodbc` với ODBC Driver 18. |
| `MIGRATION_DATABASE_URL` | URL riêng cho tiến trình Alembic trong Compose. |
| `REDIS_URL` | URL Redis dùng cho readiness, broker và trạng thái job Celery. |
| `JWT_SECRET` | Khóa ký JWT riêng của môi trường. Production yêu cầu ít nhất 32 byte. |
| `MODEL_PATH` | Đường dẫn artifact khởi tạo. Compose dùng `/app/release/runtime/financial_distress_model.joblib`. |
| `MODEL_ARTIFACTS_DIR` | Kho artifact theo đường dẫn trong registry. Compose dùng volume tại `/model-artifacts`. |
| `REPORTS_RETENTION_DAYS` | Số ngày giữ file báo cáo, mặc định 30. |
| `CORS_ORIGINS` | Mảng JSON origin được phép. |
| `APP_ENV` | Môi trường Compose. Khi chạy backend trực tiếp, dùng biến `ENV`. |

API cache model đang hoạt động theo ID trên từng tiến trình. Artifact mặc định có hợp đồng 24 tỷ số và threshold validation `0.1981257097891893`. Loader hỗ trợ pipeline sklearn đã fit với `predict_proba()` hoặc bundle có `pipeline`, `feature_names` và `threshold`. Sidecar tùy chọn là `<tên-model>.metadata.json` hoặc `metadata.json` cạnh artifact. Khi artifact không khai báo version, API dùng mã từ SHA-256. API và worker đọc kho artifact, còn tiến trình setup và lệnh đăng ký có quyền ghi.

## Xác thực và audit

- `POST /api/v1/auth/login` nhận JSON `email` và `password`, rồi trả `access_token`, `token_type`, `expires_in` (giây) và `user_info`.
- `GET /api/v1/auth/me` trả thông tin người dùng từ token Bearer. Token thiếu, sai hoặc hết hạn trả `401`.
- Các endpoint inference kỹ thuật `/predict`, `/predict/batch` và `/model-info` yêu cầu quyền `admin` hoặc `analyst`. Các endpoint dự báo từ số liệu riêng chấp nhận mọi tài khoản đã đăng nhập.
- Login và predict (cả đơn lẻ lẫn batch) ghi vào `audit_logs`, kể cả request bị từ chối. Payload gồm method, endpoint, mã HTTP và thời gian xử lý theo mili giây. `user_id` là `NULL` khi chưa xác thực được. API quản trị dùng cùng cơ chế cho request bị từ chối và ghi bản ghi riêng cho thao tác thành công.

## Companies API

Các route bên dưới dùng tiền tố `/api/v1/companies` và chấp nhận token Bearer của `viewer`, `analyst` hoặc `admin`. API đọc dữ liệu đã lưu trong `companies`, `financial_features` và `scores`.

| GET | Dữ liệu trả về |
|---|---|
| `/api/v1/companies?exchange=HOSE&search=AAA&page=1&page_size=20` | Danh sách theo ticker và tổng số kết quả khớp. `search` tìm chuỗi trong ticker hoặc tên công ty, không phân biệt hoa thường. |
| `/{ticker}` | Profile và score mới nhất, gồm prediction, threshold, risk level, percentile và model version. Công ty chưa được chấm điểm có các trường score bằng `null`. |
| `/{ticker}/score-history?years=5` | Một score mỗi năm, theo thứ tự năm tăng dần trong cửa sổ tính từ năm có score gần nhất. |
| `/{ticker}/score-breakdown?year=2025` | Các yếu tố theo trị tuyệt đối đóng góp giảm dần. Bỏ `year` để dùng score mới nhất. Năm chưa được chấm điểm trả `404`. Score chưa có giải thích trả danh sách rỗng. |
| `/{ticker}/financial-trend?metric=debt_to_assets&years=5` | Giá trị của key trong `feature_data`, theo cửa sổ tính từ năm có dữ liệu tài chính gần nhất. Năm có bản ghi nhưng thiếu tỷ số trả `null`. |
| `/{ticker}/peers?year=2025` | Danh sách và số lượng peer, trung bình, percentile và số quan sát cho từng chỉ số. Bỏ `year` để dùng năm tài chính gần nhất. |

Khi có nhiều model version trong cùng năm, API lấy bản ghi có `scored_at` mới nhất và dùng ID bản ghi để phân giải trường hợp trùng thời điểm. Mức rủi ro là `high` từ ngưỡng trở lên, `medium` từ nửa ngưỡng đến dưới ngưỡng và `low` dưới nửa ngưỡng. Percentile của score trên profile so sánh với các công ty cùng năm và model version. Percentile nằm trong khoảng 0–100, tăng theo giá trị và dùng hạng trung bình cho các giá trị bằng nhau.

Peer phải cùng sàn và cùng nhóm quy mô. API chia nhóm theo ba khoảng percentile của `total_assets` dương cùng sàn trong cùng năm. `industry_average` lấy từ các công ty khác cùng ngành, cùng sàn và cùng năm ở mọi nhóm quy mô. Nếu công ty thiếu `feature_data.industry` hoặc ngành không có quan sát hợp lệ, trường này trả `null`. Số peer phản ánh dữ liệu thực tế. Trung bình và percentile từng chỉ số bỏ qua quan sát thiếu giá trị. So sánh score dùng cùng model version.

## Screening API

Các route dùng tiền tố `/api/v1/screening` và token Bearer. Bảng xếp hạng gồm công ty có dữ liệu tài chính hoặc có score của model đang nạp trong năm được chọn. Công ty chưa có score của model đó nhận `score: null`.

| Phương thức và đường dẫn | Thao tác |
|---|---|
| `GET /options` | Danh sách năm có dữ liệu, chỉ tiêu hỗ trợ sàng lọc và ngưỡng cảnh báo hiện hành. |
| `GET /ranking?year=2025&page=1&page_size=50&sort_by=score&order=desc` | Trả `items`, `page`, `page_size` và `total`. Có thể lọc `exchange=HOSE` hoặc `exchange=HNX` và sắp xếp theo `score`, `ticker`, `name`, `exchange` hoặc feature của model. Giá trị thiếu nằm cuối và các dòng đồng hạng xếp theo ticker. |
| `POST /filter` | Trả danh sách công ty khớp điều kiện và sàn nếu có, xếp theo score giảm dần rồi theo ticker. Có thể gửi `conditions: {}` khi đã chọn sàn. |
| `POST /views` | Lưu bộ lọc với `name` và `filters`. Gửi toàn bộ body của `/filter` trong `filters`. |
| `GET /views` | Liệt kê saved view của người gọi. |
| `GET /views/{id}/run` | Chạy lại bộ lọc đã lưu trên dữ liệu hiện tại của năm đã chọn. |
| `DELETE /views/{id}` | Xóa saved view của người gọi. |

Ví dụ body của `/filter`:

```json
{
  "year": 2025,
  "logic": "AND",
  "conditions": {
    "debt_to_assets": {"operator": "gt", "value": 0.7},
    "ebit_to_assets": {"operator": "lt", "value": 0},
    "score": {"operator": "gt", "value": 0.6}
  }
}
```

`logic` mặc định là `AND` và hỗ trợ `OR`. `gt`, `gte`, `lt`, `lte` và `eq` nhận một số. `between` nhận `[min, max]` và tính cả hai đầu mút. `in` nhận một danh sách số. Giá trị thiếu không thỏa điều kiện so sánh. Ngoài `score`, các khóa trong `conditions` phải thuộc danh sách `feature_names` của model đang nạp. API trả `400` kèm tên feature khi khóa không hợp lệ.

## Portfolio API

Portfolio mặc định gồm toàn bộ công ty có score trong năm được chọn. Các route dùng `/api/v1/portfolio` và chấp nhận token Bearer của `viewer`, `analyst` hoặc `admin`. Bỏ `year` để dùng năm mới nhất có score.

| GET | Dữ liệu trả về |
|---|---|
| `/summary?year=2025` | Tổng số công ty, số lượng và tỷ lệ theo `low`, `medium`, `high`. `previous_year` trả cùng các KPI cho năm liền trước. `delta` gồm chênh lệch số lượng và điểm phần trăm, hoặc `null` nếu thiếu score ở một trong hai năm. |
| `/distribution?year=2025&group_by=exchange` | Phân bố rủi ro theo sàn. Dùng `group_by=size_bucket` để chia theo quy mô. Tỷ lệ tính trên tổng số công ty có score trong từng nhóm. |
| `/movers?year=2025&direction=worse&limit=20` | Công ty có score ở hai năm liền nhau, xếp theo `score` năm hiện tại trừ `previous_score`. `worse` lấy delta dương lớn nhất, `better` lấy delta âm nhỏ nhất. Response trả cả hai model version. |
| `/trend?years=5` | Cửa sổ năm liên tục kết thúc ở năm có score gần nhất. Mỗi năm có `high_risk_count` và `total_companies`. |
| `/sector-heatmap?year=2025` | Ma trận ngành × mức rủi ro, lấy ngành từ `feature_data.industry`. Nếu năm đó thiếu ngành cho toàn bộ công ty có score, response trả `group_by=size_bucket` và `fallback_reason=no_industry_data`. |

API dùng score mới nhất của từng công ty trong năm theo cùng quy tắc với Companies. Nhóm quy mô dùng ngưỡng percentile của `total_assets` dương trên cùng sàn và cùng năm, gồm cả công ty chưa có score khi tính ngưỡng. `group: null` giữ các công ty có score nhưng thiếu thông tin phân nhóm. Redis lưu từng kết quả trong 300 giây. API đọc SQL Server khi Redis gặp lỗi.

## Watchlist API

Các route dùng tiền tố `/api/v1/watchlists` và token Bearer. Analyst quản lý danh sách của mình. Admin xem mọi danh sách đang hoạt động và quản lý danh sách mình sở hữu. Viewer thấy danh sách rỗng khi chưa có cơ chế chia sẻ.

| Phương thức và đường dẫn | Thao tác |
|---|---|
| `POST /api/v1/watchlists` | Tạo danh sách với `name` và `description` tùy chọn. |
| `GET /api/v1/watchlists` | Liệt kê các danh sách đang hoạt động theo quyền truy cập. |
| `GET /{id}` | Xem items, score, thay đổi và alert mới. Lưu mốc xem riêng cho người dùng hiện tại. |
| `PATCH /{id}`, `DELETE /{id}` | Sửa tên hoặc mô tả, hoặc đánh dấu danh sách đã xóa bằng `is_active=false`. |
| `POST /{id}/items` | Thêm một công ty theo `ticker`, kèm `note`, `status` và `assigned_to` tùy chọn. Ticker đã có trong danh sách trả `409`. |
| `PATCH /{id}/items/{company_id}`, `DELETE /{id}/items/{company_id}` | Sửa ghi chú, trạng thái, người phụ trách hoặc xóa item. Gửi `null` để bỏ ghi chú hoặc người phụ trách. |
| `GET /{id}/changes?since=2026-11-01` | Trả các item có score hoặc mức rủi ro khác so với mốc `since`. Bỏ `since` để dùng lần mở chi tiết gần nhất. Route này giữ nguyên mốc xem. |

Trạng thái item gồm `new` (mặc định), `under_review`, `resolved` và `monitoring`. `assigned_to` nhận ID của một người dùng đang hoạt động. Mọi thao tác tạo, sửa và xóa thành công ghi một dòng vào `audit_logs` trong cùng giao dịch.

Score mới nhất dùng năm tài chính gần nhất, sau đó dùng `scored_at` và ID. API lưu score đã hiển thị tại lần mở chi tiết gần nhất của từng người dùng. Với một mốc `since` khác lần xem gần nhất, API so sánh dựa trên các bản ghi lịch sử còn trong `scores`. `since` nhận ngày hoặc thời điểm ISO, dùng UTC khi thiếu múi giờ. Lần xem đầu trả `previous_viewed_at: null` và các alert chưa đọc thuộc rule của người đang xem. Các lần tiếp theo trả alert phát sinh sau mốc xem trước. Nếu một công ty đã được xem nay có score lần đầu, `score_changed` là `true` và `score_delta` là `null`.

Chạy `alembic upgrade head` trước khi dùng API. Migration `0002` thêm cờ hoạt động và bảng mốc xem. Migration `0003` cập nhật hai bảng alerts mà màn hình chi tiết watchlist sử dụng.

## Alerts API

Các route dùng tiền tố `/api/v1/alerts` và token Bearer. Analyst và admin quản lý rule của mình. Inbox hiển thị alert của rule do người dùng sở hữu và alert được giao cho họ.

| Phương thức và đường dẫn | Thao tác |
|---|---|
| `POST /rules` | Tạo rule với `name`, `rule_type`, `config` và `scope`. Scope mặc định là `"all"`. Dùng `{"watchlist_id": 123}` để giới hạn vào watchlist đang hoạt động của mình. |
| `GET /rules` | Liệt kê rule của người gọi, gồm cả rule đang tắt. |
| `PATCH /rules/{id}` | Sửa tên, scope, `is_active` hoặc các khóa gửi trong `config`. |
| `DELETE /rules/{id}` | Xóa rule khỏi danh sách. Các alert đã phát sinh vẫn có trong inbox. |
| `GET /api/v1/alerts` | Lọc theo `is_read`, `severity`, `company_id`, `date_from`, `date_to` và `unresolved`. Dùng `page` và `page_size` để phân trang. |
| `PATCH /{id}/read`, `PATCH /{id}/ack` | Đánh dấu đã đọc hoặc đã xử lý. `ack` giữ người và thời điểm xử lý đầu tiên. Dùng `unresolved=true` để xem alert còn chờ xử lý. |
| `PATCH /{id}/assign` | Chủ rule giao alert bằng `{"assigned_to": 123}` hoặc bỏ giao với `null`. Chủ rule và người được giao cùng thấy trạng thái đọc và xử lý. |

Inbox hiển thị alert mới nhất trước. Bộ lọc ngày nhận ngày ISO hoặc thời điểm ISO có múi giờ. Ngày và thời điểm thiếu múi giờ được tính theo UTC. `date_to` nhận ngày sẽ bao gồm cả ngày đó.

Mọi rule nhận `config.severity` là `info` (mặc định), `warning` hoặc `critical`. Các điều kiện áp dụng cho năm tài chính và phiên bản model của batch.

| `rule_type` | Điều kiện |
|---|---|
| `score_threshold` | Score năm batch lớn hơn `config.threshold`. |
| `score_change` | Độ lớn của chênh lệch so với năm liền trước lớn hơn `config.threshold`. Đặt `config.direction` thành `"increase"` để chỉ nhận cảnh báo khi score tăng. |
| `risk_level_change` | Mức rủi ro chuyển từ `low` năm liền trước sang `high` năm batch. |
| `missing_data` | Công ty trong watchlist chưa có score cho năm và phiên bản model của batch. Rule này yêu cầu scope watchlist. |

Để theo dõi mức tăng trên `0.1` hoặc mức điểm trên `0.5`, tạo hai rule cùng scope. Mỗi rule khớp điều kiện sẽ sinh một alert riêng.

Worker ghi điểm rồi đánh giá rule với cùng năm và model version trong một giao dịch. Mỗi bộ `(batch_id, rule_id, company_id)` tạo tối đa một alert. Khi cần đánh giá riêng dữ liệu đã có, gọi `app.workers.alerts.evaluate_alert_rules.delay(year)` cho model production hoặc `evaluate_batch_alerts.delay(batch_id, fiscal_year, model_version)` để chỉ định phiên bản và ID batch.

## Reporting API

Các route dùng tiền tố `/api/v1/reports` và token Bearer. Ba route tạo báo cáo trả `201` cùng `report_id` và `download_url`.

| Phương thức và đường dẫn | Kết quả |
|---|---|
| `POST /company/{ticker}` | Tạo PDF với dự báo năm mới nhất hoặc năm được chọn qua `?year=2024`, diễn giải, lịch sử đến kỳ đã chọn và đối chiếu doanh nghiệp cùng quy mô. |
| `POST /watchlist/{id}` | Tạo Excel cho danh sách có thể xem. Mỗi công ty có một dòng với score mới nhất, model version, trạng thái và ghi chú. |
| `POST /screening` | Tạo Excel từ body có dạng `{"filters":{"year":2025,"conditions":{"score":{"operator":"gte","value":0.5}}}}`. Bộ lọc dùng cùng schema và model hiện hành với `POST /api/v1/screening/filter`. |
| `GET /api/v1/reports` | Liệt kê báo cáo của mình từ mới đến cũ. Admin xem được báo cáo của mọi người dùng. |
| `GET /{id}/download` | Tải file bằng token của người đã tạo báo cáo. Trả `404` nếu file thiếu hoặc báo cáo thuộc người khác. |

Nếu score chưa lưu breakdown, PDF có thể dựng lại đóng góp từ đầu vào tài chính đã lưu khi model version khớp và chạy lại cho ra cùng score. PDF hiển thị tình trạng dữ liệu khi breakdown hoặc peer không có sẵn. Footer ghi model version, thời điểm tạo theo UTC và disclaimer `retrospective research, not point-in-time backtest`.

Mỗi lượt tạo báo cáo và tải file hợp lệ ghi `report.create` hoặc `report.download` vào `audit_logs` cùng người dùng, thời điểm, ID báo cáo và model version. Nếu một watchlist dùng nhiều phiên bản, `model_version` là `mixed` và `model_versions` liệt kê từng phiên bản. Watchlist chưa có score dùng `none` với danh sách phiên bản rỗng.

Chạy `alembic upgrade head` để áp dụng migration `0004` trước khi dùng Reporting API. File nằm trong `storage/reports/{user_id}/{report_id}.pdf|.xlsx`. Khi chuyển môi trường hoặc khôi phục dữ liệu, sao lưu và khôi phục cả cơ sở dữ liệu cùng thư mục báo cáo.

## Admin API

Tất cả route dưới đây dùng tiền tố `/api/v1/admin` và token Bearer của admin. Chạy `alembic upgrade head` trước khi khởi động API.

| Phương thức và đường dẫn | Thao tác |
|---|---|
| `GET /users` | Liệt kê tài khoản. Lọc tùy chọn theo `role` và `is_active`. |
| `POST /users` | Tạo tài khoản với `email`, `password` và `role` là `admin`, `analyst` hoặc `viewer`. `full_name` mặc định dùng email. |
| `PATCH /users/{id}` | Chỉ đổi `role`. Các trường khác, bao gồm `password` và `is_active`, bị từ chối (422). |
| `DELETE /users/{id}` | Vô hiệu hóa tài khoản và giữ thông tin để truy vết. |
| `GET /audit-logs` | Lọc theo `user_id`, `action`, `entity_type`, `date_from` và `date_to`. Kết quả mới nhất trước và dùng `page`, `page_size` để phân trang. |
| `GET /model-versions` | Liệt kê version, stage, metrics và thông tin huấn luyện, promote. |
| `POST /model-versions/{id}/promote` | Chuyển version từ `staging` sang `production` và chuyển các version production trước đó sang `archived`. |
| `POST /model-versions/{id}/rollback` | Với ID của model production hiện tại, kích hoạt lại version production gần nhất đã archive. |
| `POST /jobs/batch-scoring` | Gửi job chấm điểm cho một năm. Trả `202` và `task_id`. |
| `GET /jobs/{task_id}` | Xem trạng thái Celery và kết quả tổng hợp khi job thành công. |

Đổi role và vô hiệu hóa tài khoản thu hồi access token của tài khoản đó. Hệ thống luôn giữ ít nhất một admin đang hoạt động. Audit ghi người thao tác, thời điểm, đối tượng và thay đổi. Admin không thể đặt lại mật khẩu của người dùng.

Ví dụ truy vết lượt xuất báo cáo trong khoảng ngày UTC bằng `GET /api/v1/admin/audit-logs?action=export_report&entity_type=report&date_from=2026-11-22&date_to=2026-11-28`. Bộ lọc `export_report` gồm cả sự kiện `report.create` của module Reporting. Phản hồi giữ action gốc và payload có ticker, model version nếu bản ghi nguồn cung cấp. Ngày cuối bao gồm cả ngày. Truyền lại `snapshot_id` từ trang đầu khi chuyển trang để giữ cùng tập bản ghi.

## Đăng ký và phát hành model

SQL Server quản lý stage, còn Compose lưu artifact trong volume `model-artifacts`. Chạy từ thư mục gốc. Thay `/path/to/trusted-release` bằng thư mục tuyệt đối chứa model và metadata.

```sh
docker compose run --rm --no-deps -v /path/to/trusted-release:/import:ro release-init \
  python /app/scripts/register_model.py --model /import/model.joblib --metadata /import/metadata.json
```

Metadata JSON nhận `model_version`, `trained_at` có múi giờ và `metrics` dạng object. Script cũng đọc các tên tương ứng từ notebook `run_id`, `completed_utc` và `selected_test_metrics`. Có thể khai báo `feature_names` và `threshold` trong metadata nếu artifact cần chúng. Script kiểm tra dự đoán, lưu SHA-256 và trả ID của version ở stage `staging`.

Promote và rollback kiểm tra artifact trước khi đổi stage và ghi audit trong cùng giao dịch. Nếu kiểm tra thất bại, API trả `409` và giữ stage hiện tại. API áp dụng version production cho các dự đoán tiếp theo mà không cần restart. Khi registry chưa có production, inference API dùng artifact khởi tạo từ `MODEL_PATH`. Nếu artifact production không khả dụng, inference và readiness trả `503`, còn API quản trị cho phép chọn một phiên bản hợp lệ.

## Batch scoring và lịch chạy

Beat gửi job lúc 02:00 sáng Chủ nhật, giờ Việt Nam. Job định kỳ chọn năm lớn nhất trong `financial_features` và tính lại bằng model production hiện hành. Sau khi nhập dữ liệu cho một năm cụ thể, admin có thể gửi job ngay bằng body sau.

```json
{"year": 2025, "overwrite": true}
```

Bỏ `overwrite` để bỏ qua các điểm đã có cho cùng công ty, năm và phiên bản. Có thể truyền `model_version_id` để chấm bằng một phiên bản chỉ định. Lượt chạy này ghi điểm và sinh alert cho phiên bản đã chọn. Dòng có đầu vào lỗi được đếm trong `errors`. Nếu dòng đó đã có điểm, worker giữ điểm cũ. Khi batch ghi điểm mới, worker làm mới cache tổng quan sau khi commit.

Poll `GET /api/v1/admin/jobs/{task_id}` cho đến `SUCCESS` hoặc `FAILURE`. Kết quả thành công gồm `scored`, `skipped`, `errors`, `alerts_created` và thông tin năm, model. Redis giữ kết quả 7 ngày. Celery cũng dùng `PENDING` cho ID chưa có trạng thái hoặc đã hết hạn. Tìm kết quả batch lâu hơn trong `audit_logs` với action `batch_scoring` và task ID trong `entity_id`. Các lỗi SQL Server hoặc lock của batch được retry tối đa 3 lần với khoảng chờ tăng theo cấp số nhân.

Beat gửi tác vụ dọn report lúc 03:00 sáng Chủ nhật, giờ Việt Nam. Worker xóa file PDF hoặc Excel đã quá hạn giữ theo thời điểm sửa file. Bản ghi report và audit vẫn lưu để truy vết.

## Inference API

- `POST /api/v1/inference/predict` nhận `{"features": {...}}`.
- `POST /api/v1/inference/predict/batch` nhận mảng các request cùng dạng và trả kết quả theo thứ tự đầu vào. Mảng rỗng trả `400`.
- Hai route predict nhận query `model_version_id` tùy chọn để chạy thử một version đã đăng ký.
- `GET /api/v1/inference/model-info` trả version đang hoạt động, thứ tự feature, threshold, `trained_at`, `metrics` và thời điểm nạp model theo UTC.

Mỗi tỷ số phải là số hữu hạn. Thiếu hoặc thừa feature trả `422`. `score` là đầu ra `predict_proba` cho lớp `1`. `prediction` bằng `1` khi `score >= threshold_used`. `feature_contributions` dùng log-odds của lớp `1` cho các cột sau tiền xử lý, bao gồm cột chỉ báo thiếu dữ liệu nếu model có. Trường này trả `null` khi không có đóng góp khả dụng. Swagger UI có tại `/docs`.

### Dự báo từ số liệu doanh nghiệp riêng

- `GET /api/v1/inference/company/model-info` công bố phiên bản, các tỷ số và khả năng nhận báo cáo của mô hình hiện hành.
- `POST /api/v1/inference/predict/statements` nhận `current`, `previous`, `report_scope` và `entity_type`. Hai báo cáo cần là hai năm liền kề của cùng doanh nghiệp phi tài chính, có EBIT ghi trực tiếp và chi phí lãi vay từ 0 trở lên. Hệ thống kiểm tra cân đối với dung sai 1% và cần tính được ít nhất 9/12 tỷ số ở mỗi năm. Tỷ số thiếu vẫn là `null` trong phần đối chiếu.
- `POST /api/v1/inference/predict/company-ratios` nhận `year`, `entity_type` và đủ 24 tỷ số hữu hạn trong `features`. Tỷ số phần trăm truyền ở dạng phân số, chẳng hạn 25% là `0.25`. Các hệ số thanh toán và doanh thu trên tài sản dùng số lần.

Hai API dự báo riêng dùng mô hình hiện hành có mục tiêu EBIT thấp hơn chi phí lãi vay ở cả hai năm liên tiếp và trả `409` khi mô hình không tương thích. Kết quả có năm dự báo, trạng thái EBIT so với lãi vay trong năm đầu vào và điểm mô hình. Yêu cầu dự báo riêng chỉ ghi metadata vận hành vào audit.

Dùng tài khoản có quyền phân tích và tệp JSON chứa `features` của doanh nghiệp cần chấm điểm. Ví dụ PowerShell sau gọi API qua frontend proxy.

```powershell
$api = 'http://127.0.0.1:8080/api/v1'
$account = Get-Credential
$login = Invoke-RestMethod -Method Post -Uri "$api/auth/login" `
  -ContentType 'application/json' `
  -Body (@{ email = $account.UserName; password = $account.GetNetworkCredential().Password } | ConvertTo-Json)
Invoke-RestMethod -Method Post -Uri "$api/inference/predict" `
  -Headers @{ Authorization = "Bearer $($login.access_token)" } `
  -ContentType 'application/json' -InFile ./features.json
```

Khi chạy Uvicorn trực tiếp từ `backend/`, cấu hình URL SQL Server và Redis của môi trường phát triển. Có thể đặt `MODEL_PATH=../release/runtime/financial_distress_model.joblib` trong `.env`. Xem [cấu hình production](../README.md#triển-khai-production) để triển khai với các dịch vụ riêng.

## Migration và nhập dữ liệu

Alembic dùng URL SQL Server của backend. Hai tiến trình `db-init` và `release-init` chạy trước API. Có thể kiểm tra revision và nhập lại snapshot đã chốt bằng các lệnh sau.

```sh
docker compose exec api alembic current
docker compose run --rm --no-deps release-init
```

Importer kiểm tra checksum trước khi nạp vào database. Snapshot có 693 doanh nghiệp, 9.895 bản ghi doanh nghiệp-năm từ 2006–2025 và 8.984 điểm từ phiên bản model đóng gói. Các thao tác import có thể chạy lại và dùng cùng khóa SQL Server với batch scoring.

Khi thay đổi schema, tạo revision trong backend bằng `alembic revision --autogenerate -m "mô tả thay đổi"` và xem SQL sinh ra trước khi deploy.

Importer tra tên tiếng Việt theo mã chứng khoán từ danh mục đi kèm. Migration `0006` bổ sung tên cho các bản ghi cũ đang lưu mã ở trường tên. Mã ngoài danh mục dùng mã chứng khoán làm giá trị dự phòng. [Danh mục ngày 29/11/2026](app/db/company_names_20261129.csv)

Danh mục ghi nguồn cho từng mã, gồm hai danh sách chứng khoán và ba công bố dành cho các mã BCG, PSH và VE8. [SSI iBoard](https://iboard-query.ssi.com.vn/stock/stock-info), [VNDIRECT](https://api-finfo.vndirect.com.vn/v4/stocks), [Bamboo Capital](https://bamboocap.com.vn/quan-he-nha-dau-tu/cong-bo-thong-tin/2026/cbtt-ve-viec-nhan-quyet-dinh-huy-niem-yet-co-phieu-bcg-tren-hose), [HOSE](https://staticfile.hsx.vn/Uploads/News/e9f173111262445bab199472351d7329/20250422_20250421%20-%20Danh%20sach%20bo%20sung%20khong%20duoc%20giao%20dich%20ky%20quy-CCC-%20Ra%20TVB.pdf), [VSDC](https://www.vsd.vn/vi/ad1/183399).

Importer lưu 26 chỉ tiêu công bố từ ba loại báo cáo trong `financial_features.feature_data.reported_financials`, cùng sàn theo năm và loại báo cáo. Đơn vị VND lấy theo từ điển của nguồn. Chạy lại lệnh trên để bổ sung chỉ tiêu cho SQL Server hiện có. Import giữ dấu của báo cáo gốc, giữ số 0 và bỏ trống các chỉ tiêu thiếu hoặc có các dòng tương ứng bất nhất. Các tỷ số tài chính dùng cho sàng lọc và đối chiếu có thể được tính từ báo cáo của doanh nghiệp chưa có dự báo. Chúng được lưu riêng trong `reported_ratios` để giữ nguyên dữ liệu đủ điều kiện chấm điểm và điểm đã lưu.

## Phân tích báo cáo và Altman

Hai API đều yêu cầu tài khoản có quyền đọc dữ liệu.

| Endpoint | Nội dung |
| --- | --- |
| `GET /api/v1/analytics/market?year=2025&years=8&exchange=HOSE` | Kỳ báo cáo, độ phủ, phân phối điểm, tỷ lệ rủi ro theo sàn và các quan sát ghép cặp ML–Altman. |
| `GET /api/v1/analytics/companies/FPT?years=8` | Số liệu báo cáo từng năm, điểm ML, kết quả Altman và đóng góp của bốn tỷ số. |

Altman Z″ bằng tổng bốn thành phần `6.56 × vốn lưu động / tài sản`, `3.26 × lợi nhuận giữ lại / tài sản`, `6.72 × EBIT / tài sản` và `1.05 × vốn chủ sở hữu sổ sách / nợ phải trả`. Ngưỡng tham chiếu là dưới `1.1` cho vùng kiệt quệ, trên `2.6` cho vùng an toàn và khoảng còn lại cho vùng xám. API chỉ tính cho nhóm xác định được là phi tài chính. Kỳ thiếu dữ liệu, mẫu số không hợp lệ, loại doanh nghiệp chưa xác định và báo cáo tài chính chuyên ngành có mã trạng thái riêng. [Công thức và biến thể của Altman](https://archive.nyu.edu/jspui/bitstream/2451/26762/2/S-CDM-02-11.pdf)

Điểm ML dùng lần chấm mới nhất theo doanh nghiệp và năm. Biểu đồ xu hướng dùng mẫu số đủ dữ liệu riêng cho từng phương pháp. Heatmap dùng sàn theo kỳ công bố khi có, và sàn trong danh mục cho bản ghi lịch sử chỉ còn điểm. Histogram ghép cận dưới vào từng nhóm và ghép điểm `1.0` vào nhóm cuối. Luồng E2E đối chiếu số liệu FPT và phép tính Altman trực tiếp với Parquet.

## Chạy test

Từ `backend/`, dùng Python 3.11 và một virtual environment riêng.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e '.[test]'
$env:PYTHONPATH = (Resolve-Path ..).Path
python -m pytest tests/
```

Trong Bash, kích hoạt bằng `source .venv/bin/activate`, rồi dùng `PYTHONPATH=.. python -m pytest tests/` để giữ namespace fixture ở workspace root. Các test tích hợp cần Microsoft ODBC Driver 18 và SQL Server 2022 hoặc mới hơn. Dùng `MSSQL_TEST_DATABASE_URL` trỏ đến một database SQL Server trống dành riêng cho kiểm thử. Test tạo và xóa schema trong database đó. Khi biến này không được đặt, Testcontainers khởi động một SQL Server 2022 tạm qua Docker. Các test độc lập và biên dịch DDL vẫn chạy khi môi trường thiếu SQL Server hoặc driver.

### Kiểm thử end-to-end với dữ liệu thật

Từ workspace root trong PowerShell, chạy lệnh sau với Docker Desktop ở chế độ Linux containers.

```powershell
& ./backend/tests/run-real-data-e2e.ps1 -BackendRegression
```

Script tạo một Compose project riêng. Nó kiểm tra Alembic, model release, khả năng import lại, các endpoint công khai qua frontend proxy, tác vụ worker, file báo cáo và MLflow. Bỏ `-BackendRegression` để chỉ chạy E2E. Script dọn các container và volume kiểm thử sau khi kết thúc.
