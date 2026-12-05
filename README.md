# RiskDesk v1.0.0

Chức năng nghiên cứu **Dự báo phá sản** có màn hình nhập tay và biểu đồ riêng. Xem [phạm vi, đơn vị đầu vào và cách tái lập](docs/bankruptcy/README.md) trước khi sử dụng. Mô hình này độc lập với mô hình kiệt quệ HOSE/HNX.

RiskDesk phân tích báo cáo tài chính và sàng lọc rủi ro kiệt quệ của doanh nghiệp HOSE/HNX. Bản phát hành đóng gói frontend, API, tác vụ nền, model inference và bộ dữ liệu báo cáo được chốt theo phiên bản.

## Chạy sau khi clone

Cần Git, Docker ở chế độ Linux containers và Docker Compose 2.24.4 trở lên. Stack cục bộ dùng SQL Server 2022 Developer trên máy x86-64. Nên cấp Docker ít nhất 6 GB RAM. Lần build đầu cần Internet để lấy image và thư viện.

Chạy từ thư mục gốc của repo.

| Môi trường | Lệnh |
| --- | --- |
| Windows | Mở `run.cmd` hoặc chạy `powershell -ExecutionPolicy Bypass -File .\run.ps1`. |
| Linux hoặc WSL | Chạy `./run.sh`. |

Mở [RiskDesk](http://127.0.0.1:8080/) và chọn **Đăng ký** để tạo tài khoản Người xem. Để cấp tài khoản quản trị, chạy lệnh sau và nhập mật khẩu theo lời nhắc của CLI.

```sh
docker compose exec api python -m app.db.create_admin --email "your-email@your-domain.com" --name "Your name"
```

Launcher tự tạo `.env` với tên Compose project riêng, mật khẩu SQL và khóa JWT ngẫu nhiên. Compose chạy Alembic, kiểm tra SHA-256, nhập dữ liệu và đưa model đi kèm lên production stage khi registry chưa có model đang hoạt động. Lần chạy lại giữ dữ liệu, tài khoản và model đang được vận hành.

```sh
docker compose ps -a
curl -f http://127.0.0.1:8080/ready
docker compose logs --tail=100 db-init release-init api worker
docker compose down
```

Hai container `db-init` và `release-init` kết thúc với mã `0` sau khi thiết lập. `docker compose down` giữ các volume. Có thể đổi `RISKDESK_WEB_PORT` trong `.env` nếu cổng 8080 đã dùng. Bật MLflow cục bộ bằng `./run.sh --mlflow` hoặc `./run.ps1 -Mlflow`. MLflow phục vụ tại cổng 5000 qua loopback.

## Phát triển và kiểm thử

Giữ stack đang chạy và bật cấu hình dev để API tải lại khi sửa `backend/app`. Worker dùng source trong image và được build lại bằng launcher sau khi sửa tác vụ nền. Dùng Node.js 24 cho frontend.

```sh
docker compose -f compose.yaml -f compose.override.yaml -f compose.dev.yaml up --wait api
cd frontend
npm ci
npm run dev
```

Vite chạy ở cổng 5173 và proxy tới API ở cổng 8000. Trong `frontend/`, chạy `npm test` và `npm run build`. Khi thay đổi OpenAPI, chạy `npm run generate:api` với API đang chạy ở cổng 8000.

Từ thư mục gốc, chạy `pwsh -File backend/tests/run-real-data-e2e.ps1 -BackendRegression` để kiểm tra stack riêng trên SQL Server, Redis và Celery với dữ liệu phát hành. CI chạy cùng lệnh trên Linux và kiểm tra frontend bằng Node.js 24.

## Triển khai production

> **Triển khai Vercel + AWS Lightsail Singapore (All-in-one khuyến nghị):** Xem hướng dẫn chi tiết từng bước (setup server, firewall, SSL tự động qua Caddy, SQL Server 2022 Express, Redis có mật khẩu, backup tự động và cấu hình Vercel) tại [docs/deploy-production.md](docs/deploy-production.md).

1. Cấp database SQL Server 2022+ và Redis riêng. Dùng tài khoản ứng dụng có quyền đọc, ghi dữ liệu và tài khoản chạy Alembic có quyền DDL trên cùng database. Dùng kết nối SQL mã hóa có xác thực chứng chỉ. URL Redis dùng TLS có dạng `rediss://username:encoded-password@host:6379/0?ssl_cert_reqs=required`. [Cấu hình Redis của Celery](https://docs.celeryq.dev/en/stable/userguide/configuration.html#redis-backend-settings).
2. Sao chép `.env.production.example` thành `.env.production`, giới hạn quyền đọc file và điền URL kết nối cùng khóa JWT ngẫu nhiên riêng cho môi trường. URL-encode mật khẩu có ký tự dành riêng. Giữ `APP_ENV=production` để chỉ quản trị viên cấp tài khoản.
3. Chạy các lệnh sau trên máy triển khai. Đặt reverse proxy HTTPS trước cổng loopback của frontend. Chuẩn bị sao lưu database và các volume model, báo cáo trước khi nâng cấp.

```sh
docker compose --env-file .env.production -f compose.yaml -p riskdesk-prod up --build --wait --wait-timeout 420
docker compose --env-file .env.production -f compose.yaml -p riskdesk-prod exec api \
  python -m app.db.create_admin --email "your-email@your-domain.com" --name "Your name"
```

Docker Compose chạy một tiến trình Beat trên mỗi môi trường. Giữ một instance Beat khi mở rộng API hoặc worker. Nếu nâng cấp từ database cũ, revision `0007` vô hiệu hóa ba tài khoản mẫu đã biết và gỡ bản ghi model demo theo đúng định danh. Audit và dữ liệu liên quan đến các tài khoản đó được giữ để truy vết. Cấu hình cũ dùng bind mount cho registry. Khi chuyển database cũ, sao lưu và chuyển các artifact có đăng ký vào volume `model-artifacts` theo đúng đường dẫn tương đối trong `model_versions` trước khi chạy release.

## Dữ liệu và model

- Snapshot HOSE/HNX tại revision `a86d37d960c74890d39299d3e400802f832cc789` chứa 693 doanh nghiệp, 9.895 kỳ báo cáo từ 2006–2025 và 8.984 điểm lịch sử. Danh mục nguồn và điều khoản dữ liệu có trong [data/raw](data/raw/a86d37d960c74890d39299d3e400802f832cc789/README.md). Chỉ mục báo cáo thường niên lấy từ [Zenodo](https://doi.org/10.5281/zenodo.20949551).
- API và Celery dùng artifact `sha256:6eae5a2a8537` trong [release/runtime](release/runtime/). Kết quả là tín hiệu hồi cứu theo proxy kế toán. Tài liệu chỉ rõ hạn chế đánh giá trong [run_summary.json](release/runtime/run_summary.json).
- [e2e_fin_distress.ipynb](e2e_fin_distress.ipynb) là pipeline nghiên cứu cho model nhận báo cáo thô. Chạy lại toàn bộ notebook bằng `./run.sh --research` hoặc `./run.ps1 -Research`. Pipeline dùng Python 3.11 và các phiên bản trong `requirements-lock.txt`, lưu kết quả vào `artifacts/` cục bộ. [Tài liệu gói ML v2](ML_V2_README.md).

Chi tiết các API và lệnh quản lý model có trong [tài liệu backend](backend/README.md). [Tài liệu frontend](frontend/README.md) mô tả các luồng sử dụng.
