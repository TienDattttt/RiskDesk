# Hướng dẫn Go-Live Production: Vercel + AWS Lightsail Singapore

Tài liệu này mô tả quy trình triển khai **RiskDesk** lên production theo kiến trúc **Direct API Subdomain + Caddy Auto-HTTPS**:

- **Frontend (SPA Vite + React 19):** Host trên **Vercel** (edge Singapore `sin1`) tại `https://riskdesk.<domain>`.
- **Backend + Data Plane (All-in-one):** Host trên **1 instance AWS Lightsail Singapore (`ap-southeast-1`)** tại `https://api.<domain>`, chạy Docker Compose gồm:
  - **Caddy 2.9**: Reverse proxy, tự cấp & gia hạn TLS Let's Encrypt, HTTP/3, nén zstd/gzip, giới hạn body 10 MB, security headers, chỉ cho phép `/api/*`, `/health`, `/ready`.
  - **FastAPI (`api`)**: 2 Uvicorn workers, tắt `/docs`/`/redoc`/`/openapi.json`, CORS cross-origin chuẩn (expose `X-Request-ID`, `Content-Disposition`, `Retry-After`, cache preflight 600s).
  - **Celery (`worker` + `beat`)**: 2 concurrency, tự recycle sau 200 task hoặc 350 MB RAM để chống rò rỉ bộ nhớ SHAP/matplotlib.
  - **SQL Server 2022 Express (`mssql`)**: Miễn phí cho production (giới hạn 10 GB/DB), chỉ chạy trong mạng Docker nội bộ `172.28.0.0/24` (không mở port 1433 ra ngoài), phân quyền tối thiểu giữa `riskdesk_migrator` (Alembic DDL) và `riskdesk_app` (CRUD runtime).
  - **Redis 7.4 (`redis`)**: Chỉ chạy nội bộ, bắt buộc mật khẩu (`--requirepass`), AOF bền vững, `--maxmemory-policy noeviction` (không tự xóa key thu hồi JWT hoặc queue Celery).

---

## 1. Cấu hình phần cứng & định mức tài nguyên

- **AWS Lightsail Singapore (`ap-southeast-1`):**
  - OS: **Ubuntu 24.04 LTS** (x86-64 — bắt buộc cho SQL Server 2022 Linux container).
  - Gói khuyến nghị: **4 GB RAM / 2 vCPU / 80 GB SSD** (hoặc 8 GB RAM nếu thường xuyên chạy batch scoring/SHAP đồng thời cho nhiều người dùng).
  - `setup-host.sh` sẽ tự cấu hình thêm **2 GB swap** (`vm.swappiness=10`) làm vùng đệm khi tải đột biến.
- **Định mức RAM tối đa theo container (trong `compose.lightsail.yaml`):**
  - `mssql` (Express): `1600m` (`MSSQL_MEMORY_LIMIT_MB=1400`)
  - `api` (2 workers): `1024m`
  - `worker` (2 concurrency): `900m`
  - `redis`: `320m` (`--maxmemory 256mb`)
  - `beat`: `256m`
  - `caddy`: `128m`

---

## 2. Bước 1 — Tạo instance AWS Lightsail Singapore & cấu hình mạng

1. Trong **AWS Lightsail Console**, chọn Region **Singapore (`ap-southeast-1`)**.
2. Tạo instance **Linux/Unix → OS Only → Ubuntu 24.04 LTS**, gói **4 GB RAM / 2 vCPU**.
3. Vào tab **Networking**:
   - Tạo và gắn **Static IP** cho instance (ví dụ `18.141.x.x`).
   - Cấu hình **IPv4 Firewall** chỉ mở đúng 4 luật sau:
     - `SSH (TCP 22)`: Nên giới hạn về IP cố định của quản trị viên (nếu có).
     - `HTTP (TCP 80)`: `0.0.0.0/0` (cho Let's Encrypt ACME HTTP-01 & redirect sang HTTPS).
     - `HTTPS (TCP 443)`: `0.0.0.0/0`.
     - `Custom (UDP 443)`: `0.0.0.0/0` (cho HTTP/3 QUIC trên Caddy).
   - **Tuyệt đối không mở** port `1433` (SQL Server), `6379` (Redis), `8000` (FastAPI), hoặc `8080`.

---

## 3. Bước 2 — Trỏ DNS

Tại nhà cung cấp DNS của domain (Cloudflare/Namecheap/Route53...):

| Type | Name | Value | Ghi chú |
| --- | --- | --- | --- |
| `A` | `api` | `<Lightsail Static IP>` | Bắt buộc **DNS only** (tắt proxy cam nếu dùng Cloudflare) để Caddy tự cấp SSL trực tiếp và `TRUSTED_PROXIES` giữ đúng IP client. |
| `CNAME` (hoặc `A`) | `riskdesk` (hoặc `@`) | Theo hướng dẫn domain của Vercel | Dùng cho Frontend SPA. |

Chờ DNS phân giải ổn định trước khi chạy bước deploy (`dig +short api.yourdomain.com`).

---

## 4. Bước 3 — Cài đặt & bảo mật máy chủ Lightsail

SSH vào máy chủ Lightsail, clone repo vào `/opt/riskdesk` (hoặc thư mục của bạn) và chạy script chuẩn bị host:

```bash
sudo mkdir -p /opt/riskdesk
sudo chown "$USER:$USER" /opt/riskdesk
git clone <your-repo-url> /opt/riskdesk
cd /opt/riskdesk

sudo bash deploy/lightsail/setup-host.sh
```

Script `setup-host.sh` thực hiện:
- Cài Docker Engine + Docker Compose plugin chính thức.
- Cấu hình xoay vòng log Docker (`10m` x `5` file) để không đầy ổ đĩa.
- Tạo 2 GB swapfile + tối ưu `vm.swappiness=10`.
- Bật tường lửa UFW (chỉ cho phép SSH, 80/TCP, 443/TCP, 443/UDP).
- Bật `fail2ban` chống brute-force SSH và bật cập nhật bảo mật tự động (`unattended-upgrades`).

> Đăng xuất và SSH lại 1 lần để user của bạn nhận quyền nhóm `docker`.

---

## 5. Bước 4 — Tạo `.env.lightsail` và triển khai Backend

Chạy script sinh mật khẩu ngẫu nhiên an toàn (28 ký tự cho SQL Server/Redis + 96 hex cho JWT, quyền `chmod 600`):

```bash
cd /opt/riskdesk
bash deploy/lightsail/generate-env.sh \
  --api-domain api.yourdomain.com \
  --web-domain riskdesk.yourdomain.com \
  --acme-email ops@yourdomain.com
```

*(Tùy chọn)* Nếu cần gửi email mời tài khoản / đặt lại mật khẩu qua Resend (hoặc SMTP khác), mở `.env.lightsail` và điền `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`.

Chạy lệnh deploy (script sẽ tự kiểm tra preflight quyền file, từ chối giá trị placeholder, build image, chạy `provision_lightsail` + `alembic upgrade head`, nạp dữ liệu/model, khởi động stack và kiểm tra `/ready`):

```bash
bash deploy/lightsail/deploy.sh
```

### Tạo tài khoản Quản trị (Admin) đầu tiên

Vì `APP_ENV=production` tự động tắt đăng ký công khai, tạo tài khoản Admin bằng CLI sau:

```bash
docker compose --env-file .env.lightsail -f compose.yaml -f compose.lightsail.yaml -p riskdesk-prod \
  exec api python -m app.db.create_admin --email "admin@yourdomain.com" --name "RiskDesk Admin"
```

---

## 6. Bước 5 — Cài lịch Backup tự động hằng ngày

Kiểm tra chạy thử backup ngay lập tức:

```bash
bash /opt/riskdesk/deploy/lightsail/backup.sh
ls -la /opt/riskdesk/deploy/lightsail/backups/
```

Cài cron chạy tự động lúc **02:00 sáng hằng ngày** (giữ 14 ngày gần nhất, nén `gzip` + tạo `SHA256SUMS`, hỗ trợ đồng bộ lên S3 nếu điền `BACKUP_S3_URI` trong `.env.lightsail`):

```bash
mkdir -p /opt/riskdesk/deploy/lightsail/backups
(crontab -l 2>/dev/null; echo "0 2 * * * /bin/bash /opt/riskdesk/deploy/lightsail/backup.sh >> /opt/riskdesk/deploy/lightsail/backups/backup.log 2>&1") | crontab -
```

### Khôi phục khi có sự cố (Disaster Recovery)

```bash
bash /opt/riskdesk/deploy/lightsail/restore.sh \
  --backup-dir /opt/riskdesk/deploy/lightsail/backups/<TIMESTAMP> \
  --confirm
```

---

## 7. Bước 6 — Triển khai Frontend lên Vercel

1. Truy cập **Vercel Dashboard → Add New Project** và import repository `RiskDesk`.
2. Cấu hình dự án:
   - **Root Directory:** `frontend` (bắt buộc — `frontend/vercel.json` sẽ tự áp dụng build & security headers).
   - **Framework Preset:** `Vite`.
   - **Node.js Version:** `24.x` (Settings → General → Node.js Version).
   - **Environment Variables (Production):**
     - `VITE_API_URL` = `https://api.yourdomain.com` *(không có dấu `/` ở cuối)*
3. Gắn Custom Domain `riskdesk.yourdomain.com` trong **Project Settings → Domains**.
4. Nhấn **Deploy**.

### Khóa chặt CSP sau khi gắn domain chính thức (Khuyến nghị bảo mật)

Mặc định [frontend/vercel.json](../frontend/vercel.json) dùng `connect-src 'self' https:` để deploy lần đầu không bị chặn ngay khi bạn nhập `VITE_API_URL`. Sau khi domain `api.yourdomain.com` ổn định, sửa directive `connect-src` trong `frontend/vercel.json` thành:

```text
connect-src 'self' https://api.yourdomain.com
```

và redeploy trên Vercel để khóa chặt hoàn toàn danh sách origin mà trình duyệt được phép kết nối.

---

## 8. Checklist nghiệm thu trước khi Go-Live

Thực hiện đủ các bước kiểm tra sau:

1. **Readiness & SSL:**
   ```bash
   curl -i https://api.yourdomain.com/ready
   ```
   Kỳ vọng: HTTP `200`, `{"status":"ready","checks":{"database":"ok","redis":"ok","model":"ok","vn_distress_model":"ok","us_bankruptcy_model":"ok"}}`, có `Strict-Transport-Security`, không có header `Server`.
2. **Ẩn tài liệu API nội bộ:**
   ```bash
   curl -I https://api.yourdomain.com/docs
   curl -I https://api.yourdomain.com/openapi.json
   ```
   Kỳ vọng: Đều trả về HTTP `404`.
3. **Kiểm tra Frontend & Security Headers:**
   ```bash
   curl -I https://riskdesk.yourdomain.com/
   ```
   Kỳ vọng: Có `Strict-Transport-Security`, `Content-Security-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Cache-Control: no-cache, must-revalidate`.
4. **Kiểm tra tải báo cáo cross-origin & đăng nhập:**
   - Đăng nhập bằng tài khoản Admin trên `https://riskdesk.yourdomain.com`.
   - Tạo & tải thử báo cáo PDF/Excel → kiểm tra tên file tải về đúng (nhờ `Content-Disposition` trong `Access-Control-Expose-Headers`).
   - Thử đăng nhập sai mật khẩu liên tiếp 6 lần từ 1 trình duyệt → kỳ vọng nhận thông báo HTTP `429` kèm số giây chờ (xác nhận `TRUSTED_PROXIES` + Redis rate-limit + `Retry-After` hoạt động đúng).
5. **Kiểm tra cách ly cổng dịch vụ:**
   Từ máy cá nhân (bên ngoài Lightsail), kiểm tra port `1433`, `6379`, `8000` đều bị chặn (timeout/refused).

---

## 9. Tự động cập nhật Production khi push lên `main` (CI/CD)

Workflow [.github/workflows/deploy-production.yml](../.github/workflows/deploy-production.yml) tự động phát hiện thay đổi mỗi khi push lên nhánh `main` (hoặc kích hoạt tay bằng **Actions → Deploy Production → Run workflow**):

- Nếu có thay đổi Backend / Docker / ML release → SSH vào AWS Lightsail Singapore và chạy `deploy/lightsail/deploy.sh`.
- Nếu có thay đổi `frontend/` → chạy `npm test` rồi deploy bản production mới lên Vercel.

### Khai báo Secrets trên GitHub

Vào **GitHub Repository → Settings → Secrets and variables → Actions → New repository secret** và thêm 3 secret sau:

| Secret | Giá trị |
| --- | --- |
| `LIGHTSAIL_HOST` | Static IP của AWS Lightsail (VD: `<LIGHTSAIL_STATIC_IP>`) |
| `LIGHTSAIL_USER` | `ubuntu` |
| `LIGHTSAIL_SSH_KEY` | Toàn bộ nội dung file khóa `.pem` (`-----BEGIN RSA PRIVATE KEY----- ...`) |
| `VERCEL_TOKEN` | Personal Access Token tạo tại https://vercel.com/account/tokens |
| `VERCEL_ORG_ID` | Vercel Team / Org ID (trong Vercel Project/Team Settings) |
| `VERCEL_PROJECT_ID` | Vercel Project ID (trong Vercel Project Settings → General) |
