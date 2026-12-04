# Kế hoạch Nâng cấp UI/UX & Data Storytelling cho RiskDesk

> [!IMPORTANT]
> Đây là bản kế hoạch ở giai đoạn **`/impeccable shape`** — chưa chỉnh sửa bất kỳ file code nào ở `frontend/` hay `backend/`. Mọi phân tích dưới đây đều đối chiếu trực tiếp từ mã nguồn hiện tại của 11 màn hình (`frontend/src/pages/*`), toàn bộ router/schema/model ở `backend/app/modules/*`, [PRODUCT.md](file:///d:/KiCuoiCung/DATN/financial_distress/PRODUCT.md) và [DESIGN.md](file:///d:/KiCuoiCung/DATN/financial_distress/DESIGN.md).

---

## 1. Định hướng Shape Brief

### Mục tiêu, đối tượng & quy chuẩn thiết kế
- **Đối tượng & bối cảnh:** Chuyên viên phân tích tín dụng, phân tích cổ phiếu (`analyst`), người xem (`viewer`) và quản trị viên (`admin`) theo dõi sức khỏe tài chính và tín hiệu kiệt quệ của doanh nghiệp niêm yết trên **HOSE và HNX** (cùng phân hệ tách biệt cho doanh nghiệp niêm yết **Hoa Kỳ — US GAAP**).
- **Chế độ bề mặt (Mode) & Thẩm quyền thị giác:** **Operate mode** theo kim chỉ nam **“The Quiet Credit Ledger”** đã chốt trong [DESIGN.md](file:///d:/KiCuoiCung/DATN/financial_distress/DESIGN.md): nền phẳng 4 tầng sắc độ, viền hairline `1px`, chế độ Sáng/Tối đồng bộ bằng token CSS, `Be Vietnam Pro` + `IBM Plex Mono` (`tabular-nums`, định dạng `vi-VN`, đơn vị VND/tỷ đồng), biểu đồ Recharts bọc `ChartContainer` tắt hoạt ảnh (`isAnimationActive={false}`), tuyệt đối không gradient màu mè hay số liệu bịa.
- **Khung kể chuyện dữ liệu 3 lớp (3-Layer Data Storytelling) áp dụng thống nhất trên mọi màn hình:**
  1. **Lớp 1 — Tình trạng hiện tại (What):** KPI nổi bật kèm biến động YoY (`đpt` hoặc chênh lệch điểm cùng cơ sở mô hình) và vị trí tương đối so với ngưỡng cảnh báo (`threshold`, `threshold / 2`, vùng Altman Z″).
  2. **Lớp 2 — Lý giải nguyên nhân (Why):** Yếu tố đóng góp (log-odds / SHAP dạng biểu đồ phân kỳ), diễn biến tỷ số & báo cáo tài chính nhiều năm, vị thế doanh nghiệp so với trung vị nhóm quy mô/sàn, chuyển dịch trạng thái rủi ro giữa 2 kỳ, và đối chiếu tín hiệu đồng thuận/trái chiều với Altman Z″.
  3. **Lớp 3 — Hành động tiếp theo (Next Action):** Đường dẫn một chạm liền mạch từ tín hiệu sang Hồ sơ doanh nghiệp, Sàng lọc theo tiêu chí đã lọc sẵn, So sánh tối đa 4 mã, Theo dõi trong Watchlist, xử lý Cảnh báo hoặc Xuất CSV/Excel/PDF.
- **Nguyên tắc ranh giới mô hình & dữ liệu thật 100%:**
  - Mọi biểu đồ và KPI chỉ dùng dữ liệu truy vấn từ DB thật (`scores`, `financial_features`, `alerts`, `watchlists`, `bankruptcy_assessments`, `model_versions`).
  - Bảo toàn đầy đủ cảnh báo mô hình: điểm HOSE/HNX là tín hiệu proxy kế toán hồi tố (EBIT < chi phí lãi vay 2 năm liên tiếp), chưa hiệu chuẩn xác suất vỡ nợ; màn hình Phá sản US (`#/bankruptcy`) giữ nguyên cặp màu tách biệt `#0c756e` / `#9f4d24` và phạm vi US GAAP.

```mermaid
flowchart LR
  A["Lớp 1 · Tín hiệu tổng thể<br/>(Tổng quan / Thị trường)"] --> B["Lớp 2 · Chẩn đoán nguyên nhân<br/>(Chuyển dịch kỳ · Quadrant Z″ · SHAP · Trung vị nhóm)"]
  B --> C["Lớp 3 · Hành động phân tích<br/>(Hồ sơ DN · Sàng lọc · So sánh 4 mã)"]
  C --> D["Giám sát & Báo cáo<br/>(Watchlist · Cảnh báo · PDF/Excel)"]
  E["Nghiên cứu tách biệt<br/>(Phá sản US · #/bankruptcy)"] -. "Không trộn bảng màu & đơn vị" .- A
```

---

## 2. Kế hoạch chi tiết theo 4 Cụm màn hình (11 trang)

### Cụm 1 — Phân tích Thị trường & Doanh nghiệp HOSE/HNX *(Đợt 1)*

#### 1.1. Tổng quan (`/` — [dashboard.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/dashboard.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Biểu đồ chính `HistoryChart` mới chỉ hiển thị 1 đường đơn “Tỷ lệ rủi ro cao”; chuyên viên không thấy bức tranh dịch chuyển cơ cấu **Thấp / Trung bình / Cao** qua các năm (liệu nhóm Trung bình có đang phình to làm nguồn rủi ro tiềm ẩn hay không).
  - Bảng “Biến động rủi ro” (`Movers`) chỉ hiện 5 mã tăng hoặc giảm điểm mạnh nhất, nhưng **không cho biết toàn thị trường có bao nhiêu doanh nghiệp vừa nhảy bậc rủi ro** (ví dụ: bao nhiêu mã từ Thấp/Trung bình chuyển lên Cao, bao nhiêu mã thoát khỏi vùng Cao).
  - Thiếu dải tóm tắt nhanh trạng thái cá nhân/hệ thống (số cảnh báo chưa xử lý, danh mục đang theo dõi có bao nhiêu mã rủi ro cao) khiến trang Tổng quan giống báo cáo tĩnh hơn là trạm làm việc đầu ngày.
  - Phần “Rủi ro theo nhóm” (`Groups`) đặt dropdown `Theo ngành` dù dữ liệu gốc không có ngành nghề, khiến người dùng chọn rồi mới thấy thông báo fallback sang quy mô.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng):** Giữ thẻ Spotlight nền Xanh thông sâu làm điểm neo phân bố Thấp/Trung bình/Cao + YoY `đpt`; bổ sung dải KPI phụ nhỏ gọn (gồm: Tỷ lệ rủi ro cao, Số mã mới bước vào vùng Cao năm nay, Độ phủ doanh nghiệp có điểm, và số Cảnh báo chưa xử lý của tài khoản hiện tại với liên kết thẳng tới `#/alerts`).
  - **Lớp 2 (Nguyên nhân & Chuyển dịch):**
    - Nâng cấp khối “Xu hướng rủi ro” cho phép chuyển nhanh giữa 2 góc nhìn bằng `Segmented`: **Tỷ lệ rủi ro cao** (đường `HistoryChart` kèm chú thích mốc đỉnh/biến động lớn nhất trong kỳ) và **Cơ cấu 3 mức rủi ro** (biểu đồ cột/miền chồng 100% Thấp / Trung bình / Cao qua 5–10 năm).
    - Bổ sung thẻ **Ma trận chuyển dịch rủi ro (Risk Migration Matrix 3×3)** năm `t−1 → t`: bảng ma trận trực quan (Thấp / Trung bình / Cao năm trước × Thấp / Trung bình / Cao năm nay) tô sắc độ nhẹ theo mật độ (`color-mix`), làm nổi rõ ô **Tăng bậc rủi ro** (vào vùng Cao) và **Cải thiện** (thoát vùng Cao).
    - Ở thẻ “Rủi ro theo nhóm”, chỉ hiển thị các chiều phân nhóm thực sự có dữ liệu (`Theo sàn`, `Theo quy mô tài sản`) và ghi chú minh bạch lý do chưa phân ngành khi `industry` trống (không đánh lừa bằng tùy chọn chết).
  - **Lớp 3 (Hành động):**
    - Nhấp vào từng bậc rủi ro trên thẻ Phân bố hoặc từng ô trên Ma trận chuyển dịch → nhảy thẳng sang `#/screening` với bộ lọc năm/mức rủi ro tương ứng.
    - Nâng bảng `Movers` hiển thị thêm cột **Chuyển bậc** (`Thấp → Cao`, `TB → Cao`), mở rộng nút xem nhanh 5/10 mã và liên kết thẳng sang `#/compare` với top mã biến động xấu nhất.
- **Đối chiếu dữ liệu:**
  - *Sẵn có:* `/api/v1/portfolio/summary`, `/api/v1/portfolio/distribution`, `/api/v1/portfolio/movers`, `/api/v1/alerts` (chỉ cần đếm).
  - *Cần mở rộng Backend:*
    - Mở rộng `TrendPoint` trong `GET /api/v1/portfolio/trend` thêm `low_risk_count`, `medium_risk_count` (tính ngay từ cùng query SQL đang có ở [portfolio/service.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/modules/portfolio/service.py#L281-L292)!).
    - Thêm endpoint `GET /api/v1/portfolio/transitions?year=&same_basis=true` trả về ma trận 3×3 (`from_level`, `to_level`, `count`, `percent`, tổng `upgraded_to_high`, `improved_from_high`, `unchanged`) và `Mover` thêm trường `previous_risk_level`.

#### 1.2. Thị trường (`/analytics` — [analytics.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/analytics.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Phân tích đối chiếu **Altman Z″** (`ScoreScatter`) bị giấu bên trong `<details>` đóng mặc định (`advanced = false`); trong khi đây là một trong những góc nhìn giá trị nhất để phát hiện mã có **tín hiệu trái chiều** giữa ML và kế toán cổ điển.
  - Biểu đồ `ScoreScatter` hiện chỉ vẽ 2 đường dọc ngưỡng Altman Z″ (`1,1` và `2,6`), **thiếu đường ngang ngưỡng ML (`threshold`)**, nên không tạo được **4 góc phần tư (Quadrant)** rõ ràng (Đồng thuận rủi ro cao / Đồng thuận an toàn / ML cảnh báo sớm hơn Z″ / Z″ cảnh báo nhưng ML thấp).
  - `ExchangeHeatmap` mới chỉ hiển thị 2 hàng `HOSE` và `HNX` nhưng không có thanh chú giải thang màu cường độ (`0% → 40%+`), và `aria-label` đang bị lặp chữ (`"Rủi ro theo sàn và năm và năm"` — lỗi copy thực tế ở dòng 208 `analytics.tsx`).
  - Biểu đồ `RiskHistogram` chưa đánh dấu vị trí **ngưỡng cảnh báo mô hình (`threshold`)** và **nửa ngưỡng (`threshold/2`)**, khiến cột 0,1–0,2 không cho thấy ranh giới nơi doanh nghiệp chuyển từ Thấp → Trung bình → Cao.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng):** Giữ bộ lọc Năm / Khoảng lịch sử / Sàn trên thanh công cụ gọn; trên thẻ Spotlight “Độ phủ & Rủi ro thị trường”, bổ sung thêm tỷ lệ đồng thuận giữa ML và Altman Z″ (trong số mã có đủ cả hai chỉ số) và hiển thị rõ ngưỡng mô hình hiện hành.
  - **Lớp 2 (Nguyên nhân & Đối chiếu):**
    - Nâng cấp `MarketTrend`: cho phép bật/tắt đường tham chiếu Altman Z″ bằng nút chuyển rõ ràng ngay trên header thẻ (không bắt mở `<details>` ở cuối trang) và bổ sung chế độ xem **Cơ cấu 3 mức rủi ro theo năm** từ `timeline` (`low`, `medium`, `high` đã có sẵn!).
    - Nâng cấp `RiskHistogram`: thêm 2 đường dọc `ReferenceLine` tại `threshold/2` và `threshold`, tô màu cột theo vùng rủi ro (Thấp / Trung bình / Cao) để người dùng nhìn thấy ngay phần đuôi vượt ngưỡng; click cột vẫn lọc bảng bên dưới kèm thanh chip “Đang lọc khoảng … · Xóa lọc”.
    - Đưa **Biểu đồ Quadrant (ML vs Altman Z″)** lên thành một thẻ độc lập rõ ràng (có thể thu gọn nếu muốn nhưng hiển thị mặc định khi đủ dữ liệu), vẽ đủ **đường ngang `ml_threshold`** + **2 đường dọc `1,1` và `2,6`**, ghi nhãn gọn 4 vùng (đặc biệt làm nổi 2 vùng **Đồng thuận cảnh báo** và **Tín hiệu trái chiều**), kèm nút lọc nhanh theo từng góc phần tư.
    - Nâng cấp `ExchangeHeatmap`: thêm thang chú giải cường độ rõ ràng và sửa lỗi nhãn lặp.
  - **Lớp 3 (Hành động):** Nút lọc nhanh 1 chạm trên Quadrant (“Xem X mã đồng thuận cảnh báo”, “Xem Y mã tín hiệu trái chiều”), bảng doanh nghiệp bên dưới thêm cột **Tín hiệu đối chiếu** (Đồng thuận / Trái chiều) và checkbox chọn nhanh tối đa 4 mã gửi thẳng sang `#/compare`.
- **Đối chiếu dữ liệu:**
  - *Sẵn có:* `MarketAnalytics` đã có `timeline` (`low`, `medium`, `high`, `altman_distress`, `altman_grey`, `altman_safe`), `histogram`, `companies` (`ml_score`, `risk_level`, `altman_z`, `altman_zone`), `exchange_history`, `altman` thresholds.
  - *Cần mở rộng Backend:* Bổ sung trường `ml_threshold: float | None` và `model_version: str | None` vào schema `MarketAnalytics` ([analytics/schemas.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/modules/analytics/schemas.py)) để `RiskHistogram` và `ScoreScatter` vẽ đường ngưỡng ML 100% chuẩn từ DB/runtime model.

#### 1.3. Danh mục Doanh nghiệp (`/companies` — [companies.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/companies.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Bảng danh mục hiện chỉ có đúng 3 cột trần: `Mã chứng khoán`, `Tên doanh nghiệp`, `Sàn` — **hoàn toàn không có điểm dự báo mới nhất, mức rủi ro, năm dữ liệu mới nhất, hay xu hướng nhiều năm**. Chuyên viên muốn biết công ty nào đáng lo buộc phải bấm mở từng mã một hoặc bỏ sang trang Sàng lọc.
  - Không có bộ lọc theo mức rủi ro (`Cao / Trung bình / Thấp / Chưa có điểm`) hay sắp xếp nhanh theo điểm rủi ro ngay trong danh mục.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng):** Bổ sung thanh tóm tắt nhanh độ phủ danh mục (tổng số mã khớp bộ lọc, số mã theo sàn HOSE/HNX) và hiển thị trên từng dòng bảng: **Điểm mới nhất (năm)**, **Mức rủi ro (`RiskBadge`)**, **Biến động YoY** và **Sparkline xu hướng điểm 5 năm gần nhất**.
  - **Lớp 2 (Nguyên nhân nhanh):** Tooltip khi rê/chạm vào Sparkline hiện điểm từng năm (tối đa 5 kỳ) và trạng thái thiếu dữ liệu/ngành tài chính (`Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính`) thay vì chỉ để dấu `—` khó hiểu.
  - **Lớp 3 (Hành động):** Thêm bộ lọc nhanh theo Mức rủi ro (`Segmented` hoặc `SelectField`) + sắp xếp (theo mã / điểm rủi ro cao nhất / biến động xấu nhất), và thao tác nhanh ngay trên dòng (`Xem hồ sơ`, `+ So sánh`).
- **Đối chiếu dữ liệu:**
  - *Cần mở rộng Backend:* Mở rộng `GET /api/v1/companies` (và schema `CompanySummary` hoặc tạo `CompanyDirectoryItem`) hỗ trợ tùy chọn lọc `risk_level`, `sort_by`, và trả về `latest_year`, `latest_score`, `previous_score`, `score_delta`, `risk_level`, `entity_type`, `recent_scores: list[{year, score}]` (5 năm gần nhất) bằng 1 truy vấn SQL gộp (window function trên `scores` + `financial_features`, không N+1).

#### 1.4. Hồ sơ Doanh nghiệp (`/companies/:ticker` — [company-profile.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/company-profile.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Trang chia 4 tab rời (`Tổng quan`, `Báo cáo tài chính`, `Dự báo rủi ro`, `Đối chiếu doanh nghiệp`) nhưng tab mặc định `Tổng quan` chỉ có các ô số phẳng — **không có bất kỳ biểu đồ nào ở viewport đầu tiên**, không có đường xu hướng điểm, không có thanh vị trí so với ngưỡng, và yếu tố ảnh hưởng bị đẩy sang tab thứ 3.
  - Ở tab `Dự báo rủi ro`, thành phần [risk-factors.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/risk-factors.tsx) chỉ liệt kê 2 danh sách gạch đầu dòng `<ul>` tên chỉ tiêu (tối đa 4 mục mỗi bên) mà **ẩn hoàn toàn độ lớn đóng góp (`contribution`)**, khiến chuyên viên không biết yếu tố nào chi phối 70% rủi ro và yếu tố nào chỉ ảnh hưởng nhẹ!
  - Biểu đồ `HistoryChart` ở tab `Dự báo rủi ro` **không vẽ đường ngưỡng cảnh báo (`reference={threshold}`)** dù `HistoryChart` đã hỗ trợ sẵn prop `reference`! Và không có dải màu phân vùng Thấp / Trung bình / Cao hay chú thích các năm xảy ra cờ Nghị định 155 / thiếu hụt EBIT < lãi vay.
  - Ở tab `Đối chiếu doanh nghiệp` (`PeerAnalysis`), API `/peers` đã trả đủ `value`, `peer_average`, `peer_median`, `percentile` cho cả `score` và 12 tỷ số, nhưng FE chỉ render bảng số trần mà **bỏ qua hẳn trường `percentile`** và không có biểu đồ định vị trực quan so với trung vị nhóm!
  - Cảnh báo Nghị định 155/2020/NĐ-CP hiện dùng chung class `.risk-summary-panel` (nền xanh thông tối giống thẻ tổng quan) thay vì sắc thái cảnh báo pháp lý rõ ràng có phân biệt mức độ (nguy cơ hủy niêm yết bắt buộc vs dấu hiệu theo dõi).
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng — ngay đầu trang & Tab Tổng quan):**
    - Thiết kế lại dải tóm tắt đầu hồ sơ: kết hợp **Thước đo điểm ML 0–1 (`ScoreGaugeTrack`)** hiển thị vị trí điểm hiện tại so với `threshold/2` và `threshold`, **bách phân vị trong toàn thị trường/nhóm quy mô**, biến động YoY, và nhãn đối chứng **Altman Z″** cạnh nhau (giữ nguyên cảnh báo proxy kế toán).
    - Chuẩn hóa hộp cảnh báo Nghị định 155 với viền nhấn đỏ thẫm (`--risk-high`) khi `decree_155_delisting_risk = true` và hổ phách (`--risk-medium`) khi chỉ là dấu hiệu theo dõi (vốn chủ âm / lỗ lũy kế / lỗ 2–3 năm liên tiếp).
    - Trên tab `Tổng quan`, đưa **Biểu đồ xu hướng điểm rủi ro 5–10 năm** (có đường ngưỡng & dải vùng Thấp/TB/Cao) và **Top yếu tố ảnh hưởng dạng thanh phân kỳ mini** xuất hiện ngay để kể trọn câu chuyện 3 lớp mà không cần nhảy qua 3 tab.
  - **Lớp 2 (Nguyên nhân sâu — Tab Dự báo, Báo cáo tài chính, Đối chiếu):**
    - **Thay thế bullet list `RiskFactors` bằng Biểu đồ thanh phân kỳ 2 chiều (`FactorDivergingChart`)**: trục gốc 0 ở giữa, thanh hướng phải màu `--risk-high` (tăng điểm rủi ro), thanh hướng trái màu `--risk-low` (giảm điểm rủi ro), hiện số đóng góp log-odds căn thẳng `tabular-nums`, có nút chuyển xem 8 yếu tố mạnh nhất / toàn bộ + bảng số liệu đối chiếu.
    - **Nâng cấp biểu đồ Lịch sử dự báo:** vẽ đầy đủ đường ngưỡng `threshold` (nét đứt `--risk-high`), nửa ngưỡng `threshold/2` (`--risk-medium`), dải vùng nền mờ Thấp/TB/Cao (tương đồng `CompanyZTrend`) và đánh dấu điểm các năm có `current_interest_shortfall = true` (EBIT < lãi vay).
    - **Đưa đối chứng Altman Z″ (`CompanyZTrend` + `ContributionWaterfall`)** ra khỏi `<details>` đóng kín thành khối rõ ràng có thể thu gọn bên dưới phần dự báo ML (khi doanh nghiệp thuộc nhóm phi tài chính có đủ số liệu).
    - **Tab Báo cáo tài chính:** bổ sung biểu đồ **Biên lợi nhuận & Khả năng trả lãi (EBIT vs Chi phí lãi vay)** song song với `FinancialBars` hiện tại để chuyên viên kiểm chứng trực quan điều kiện proxy của mô hình (`EBIT < Chi phí lãi vay 2 năm liên tiếp`).
    - **Tab Đối chiếu nhóm (`PeerAnalysis`):** bổ sung **Biểu đồ định vị vị thế doanh nghiệp so với Trung vị nhóm (`PeerPositionPlot`)** — mỗi tỷ số hiển thị thanh dải bách phân vị `0% → 100%`, mốc `Trung vị nhóm (P50)` và điểm của doanh nghiệp (mã màu xanh/đỏ theo chiều tốt/xấu của từng chỉ số tài chính như Nợ/TTS thấp là tốt, Thanh toán hiện hành cao là tốt).
  - **Lớp 3 (Hành động):** Thanh hành động cố định ở đầu hồ sơ: `So sánh với nhóm quy mô` (điền sẵn 2–3 peer gần nhất vào `#/compare`), `Theo dõi` (thêm vào Watchlist), `Tải báo cáo PDF` (đưa ra ngay thanh đầu trang thay vì chỉ ẩn trong tab `Dự báo rủi ro`), và `Tải CSV BCTC`.
- **Đối chiếu dữ liệu:**
  - *Sẵn có:* `/api/v1/analytics/companies/{ticker}` (20 năm BCTC, `ebit`, `interest_expense`, `altman` + components, `regulatory`), `/api/v1/companies/{ticker}/score-breakdown` (đã có `contribution` số thực!), `/api/v1/companies/{ticker}/peers` (đã có `percentile`, `peer_median`, `peer_average`), `/api/v1/companies/{ticker}/financial-trend`.
  - *Cần mở rộng Backend:*
    - Bổ sung `threshold: float | None` và `current_interest_shortfall: bool | None` vào `CompanyFinancialYear` trong `GET /api/v1/analytics/companies/{ticker}` ([analytics/schemas.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/modules/analytics/schemas.py) & [analytics/service.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/modules/analytics/service.py)) — dữ liệu đã có sẵn trong cột `scores.threshold` và `scores.current_interest_shortfall`!
    - Mở rộng `PeerCompany` trong `/peers` thêm `score: float | None` và `risk_level: RiskLevel | None` để danh sách doanh nghiệp cùng nhóm hiển thị ngay mức rủi ro cạnh mã chứng khoán.

---

### Cụm 2 — Sàng lọc, So sánh, Chấm điểm & Phá sản US *(Đợt 2)*

#### 2.1. Sàng lọc (`/screening` — [screening.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/screening.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Khi người dùng áp dụng bộ lọc (nhanh hoặc tùy chỉnh), trang chỉ hiển thị bảng kết quả phân trang — **không có tóm tắt trực quan về tập doanh nghiệp vừa lọc ra** (trong X mã khớp điều kiện có bao nhiêu mã Cao/TB/Thấp, trung vị Nợ/TTS hay ROA của tập lọc là bao nhiêu, phân bố điểm tập trung ở đâu).
  - Bảng kết quả chỉ hiện điểm của 1 năm tĩnh, không có **sparkline xu hướng 5 năm** hay **biến động YoY** để phân biệt mã “mới xấu đi đột ngột” với mã “rủi ro kéo dài”.
  - Giao diện xây dựng điều kiện lọc tùy chỉnh đang gập trong `<details>` và bộ lọc đã lưu đặt ở cuối trang với bảng thiếu thông tin tóm tắt bộ điều kiện (`filters`) của từng view đã lưu.
  - Chưa có nút **Lưu kết quả / thêm nhanh vào Watchlist** từ danh sách đã chọn (chỉ có nút sang So sánh và Xuất Excel).
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng tập lọc):** Thêm dải **Tóm tắt tập kết quả (Screening Summary Strip)** ngay trên bảng kết quả: tổng số mã khớp (và % trên toàn sàn), thanh cơ cấu nhỏ Thấp/Trung bình/Cao, và điểm rủi ro trung vị của tập lọc.
  - **Lớp 2 (Nguyên nhân & Xu hướng ngay trên bảng):**
    - Thêm cột **Xu hướng 5 năm (Sparkline)** và **Biến động YoY** trong bảng kết quả sàng lọc (nhóm cột Tổng quan).
    - Thêm biểu đồ **Phân bố nhanh (Mini Distribution Bar)** của tập kết quả theo khoảng điểm hoặc theo sàn HOSE/HNX (tính trực tiếp trên client khi trả full list từ `/filter`, hoặc tổng hợp nhẹ từ backend khi phân trang `/ranking`).
    - Hiển thị các điều kiện đang áp dụng thành dãy **Filter Chips** rõ ràng (có nút `×` gỡ từng điều kiện ngay lập tức mà không cần mở lại form `<details>`).
  - **Lớp 3 (Hành động):**
    - Nâng cấp thanh chọn `.comparison-tray` cho phép đồng thời: `So sánh (2–4 mã)`, `Thêm vào Danh sách theo dõi`, và `Xuất Excel`.
    - Bảng “Bộ lọc đã lưu” hiển thị tóm tắt dễ đọc bằng tiếng Việt các điều kiện của từng bộ lọc (vd: `Năm 2024 · HOSE · ROA < 0% · Nợ/TTS ≥ 70%`) trước khi bấm “Áp dụng lại”.
- **Đối chiếu dữ liệu:**
  - *Sẵn có:* `/api/v1/screening/options`, `/ranking`, `/filter`, `/views`.
  - *Cần mở rộng Backend:*
    - Mở rộng `ScreeningCompany` ([screening/schemas.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/modules/screening/schemas.py)) thêm `previous_score: float | None`, `score_delta: float | None`, `recent_scores: list[ScorePoint]` (tối đa 5 năm tính đến `year`) để vẽ Sparkline và YoY trong bảng.
    - Mở rộng `RankingPage` thêm `summary: { low: int, medium: int, high: int, unscored: int }` để dải tóm tắt luôn đúng 100% trên toàn tập chứ không chỉ trên 20 dòng của trang hiện tại.

#### 2.2. So sánh (`/compare` — [compare.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/compare.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Dù đã tải về lịch sử **20 năm** của cả 2–4 doanh nghiệp (`?years=20`), trang hiện tại **chỉ render 2 bảng số tĩnh cho đúng 1 năm** và hoàn toàn không có biểu đồ nào!
  - Không làm nổi bật chênh lệch hay vị thế tương đối giữa các mã trên cùng một hàng chỉ tiêu (rất khó quét nhanh mã nào đòn bẩy cao nhất, thanh khoản yếu nhất, hay rủi ro đang xấu đi nhanh nhất).
  - Chưa đưa **Altman Z″** và **Cảnh báo Nghị định 155** vào bảng so sánh dù `CompanyAnalytics` đã trả sẵn cả hai!
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng so sánh):** Thêm dải **Thẻ so sánh nhanh (Comparison Header Cards)** cho 2–4 mã đã chọn: điểm dự báo năm đang chọn, `RiskBadge`, biến động YoY, vùng Altman Z″ và cờ Nghị định 155 (nếu có).
  - **Lớp 2 (Trực quan hóa đa chiều — 100% dùng API hiện có):**
    - **Biểu đồ Xu hướng Đa đường (`MultiCompanyTrendChart`)**: so sánh song song 2–4 doanh nghiệp qua 5–10 năm với bộ chọn chỉ số (`Điểm dự báo rủi ro` kèm đường ngưỡng, `Altman Z″`, `Doanh thu thuần`, `Lợi nhuận sau thuế`, `Dòng tiền kinh doanh`, `Nợ / Tổng tài sản`, `Hệ số thanh toán hiện hành`).
    - **Biểu đồ Cột nhóm đối chiếu tỷ số sức khỏe tài chính** của năm đang chọn (Biên lợi nhuận gộp/ròng, Nợ/TTS, Thanh toán hiện hành) giúp mắt đọc ngay sự phân hóa giữa các mã.
    - Nâng cấp bảng `CompareTable`: bổ sung hàng `Altman Z″` + `Vùng Altman` + `Cảnh báo NĐ 155`, và giữ đường dẫn sao chép URL chia sẻ rõ ràng.
  - **Lớp 3 (Hành động):** Nút `Sao chép liên kết so sánh`, `Tải CSV`, và mở nhanh hồ sơ từng mã ở đúng năm đang đối chiếu.
- **Đối chiếu dữ liệu:**
  - *Sẵn có 100% (trừ `threshold`):* `GET /api/v1/analytics/companies/{ticker}?years=20` đã có đủ 20 năm tài chính, điểm ML, Altman Z″, Nghị định 155. Sau khi bổ sung `threshold` vào `CompanyFinancialYear` ở Cụm 1, biểu đồ xu hướng điểm trên trang So sánh cũng tự có đường ngưỡng cảnh báo!

#### 2.3. Dự báo từ số liệu (`/scoring` — [scoring.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/scoring.tsx), [statement-scoring.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/statement-scoring.tsx), [scoring-result.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/scoring-result.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Biểu mẫu nhập 2 năm BCTC dài và dàn một cột dọc (`.scoring-page`), kết quả chỉ hiện ở cuối trang nên khi chỉnh một vài số để thử kịch bản nhạy cảm (sensitivity check), người dùng phải cuộn lên xuống liên tục.
  - Phần kết quả [scoring-result.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/scoring-result.tsx) chỉ hiện con số điểm + text mô tả + bullet list `RiskFactors` ẩn trong `<details>` đóng mặc định — **chưa có thước đo điểm vs ngưỡng** và **chưa có biểu đồ thanh phân kỳ yếu tố đóng góp** hay **so sánh biến động tỷ số năm `t` vs `t−1`**.
  - Không có thanh tiến độ hoàn thiện các trường bắt buộc (như trang Bankruptcy đã có) và không làm nổi trực quan các kiểm tra kế toán sơ bộ trước khi bấm gửi.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Bố cục 2 cột Operate mode trên màn hình rộng (≥ 1100px):** Cột trái nhập liệu (gọn gàng có thanh tiến độ hoàn thành trường bắt buộc, giữ tính năng lưu nháp `sessionStorage`, tải mẫu CSV / nhập CSV / JSON), cột phải dính (`sticky`) hiển thị trạng thái sẵn sàng hoặc **Kết quả chẩn đoán 3 lớp** ngay lập tức; tự động xếp 1 cột trên màn hình hẹp.
  - **Lớp 1 (Tình trạng):** Thước đo điểm `ScoreGaugeTrack` (0 → `threshold/2` → `threshold` → 1), `RiskBadge`, trạng thái `current_interest_shortfall` (EBIT so với chi phí lãi vay năm `t`), năm dự báo `forecast_year` và đầy đủ lưu ý ranh giới mô hình.
  - **Lớp 2 (Nguyên nhân):**
    - Mở sẵn **Biểu đồ thanh phân kỳ yếu tố đóng góp (`FactorDivergingChart`)** ngay dưới thước đo điểm (từ `result.feature_contributions` đã có sẵn!).
    - Bảng tỷ số tính từ báo cáo bổ sung thêm cột **Biến động (`t` vs `t−1`)** làm nổi các tỷ số xấu đi mạnh giữa hai năm.
  - **Lớp 3 (Hành động):** Sau khi chấm điểm, cung cấp nút **Tải CSV kết quả & tỷ số**, nút **So sánh kịch bản mới** (giữ nguyên số vừa nhập và đánh dấu `stale` khi sửa số tương tự luồng chuẩn), và liên kết nhanh sang `#/screening` để xem nhóm doanh nghiệp niêm yết có mức rủi ro tương đương.
- **Đối chiếu dữ liệu:**
  - *Sẵn có 100%:* `/api/v1/inference/company/model-info`, `/predict/statements`, `/predict/company-ratios` đã trả đủ `score`, `threshold_used`, `prediction`, `current_interest_shortfall`, `feature_contributions`, `features` (cả hiện tại và `_lag1`). **Không cần sửa backend cho trang này.**

#### 2.4. Dự báo phá sản (US) (`/bankruptcy` — [bankruptcy.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/bankruptcy.tsx), [bankruptcy-charts.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/bankruptcy-charts.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - **Lệch chuẩn [DESIGN.md](file:///d:/KiCuoiCung/DATN/financial_distress/DESIGN.md):** [bankruptcy.css](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/bankruptcy.css) dùng `radial-gradient` trên `.bk-welcome`, đổ bóng ở trạng thái nghỉ trên `.bk-card`, bảng `bk-table-wrap` tự viết thay vì dùng chuẩn `DataTable`, và [bankruptcy-charts.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/bankruptcy-charts.tsx) bọc `ResponsiveContainer` trực tiếp thay vì `ChartContainer` (font trục chưa đồng bộ `IBM Plex Mono`).
  - **Tab Lịch sử (`history`):** Khi bấm “Chi tiết” một hồ sơ đã lưu (`GET /api/v1/bankruptcy/assessments/{id}`), API trả về ĐẦY ĐỦ `score`, `threshold_used`, `contributions` (18 yếu tố SHAP), `features` và `altman_z_1968` — nhưng giao diện dòng 471–479 `bankruptcy.tsx` hiện **chỉ render mỗi `AltmanUSPanel`**, bỏ rơi hoàn toàn `BankruptcyScore` và `BankruptcyFactors`!
  - **Tab CSV hàng loạt (`batch`):** Khi chạy chấm điểm lô tối đa 200 hồ sơ, kết quả chỉ hiện bảng liệt kê mà thiếu **tóm tắt phân bố lô** (số vượt ngưỡng vs dưới ngưỡng, số vùng Nguy hiểm/Xám/An toàn Altman Z 1968, biểu đồ đối chiếu ML vs Altman Z của lô vừa chạy) và thiếu nút xuất CSV kết quả lô.
  - **Khối Kiểm định mô hình (`EvaluationDisclosure`):** API `/model-info` đã trả `metrics.by_target_year` và `confusion_matrix`, nhưng hiện mới chỉ hiện bảng tĩnh 2 cột chưa trực quan hóa sự ổn định theo năm kiểm định (`by_target_year`).
  - *Lưu ý đồng bộ tài liệu:* `bankruptcy.tsx` hiện gắn nhãn `"US GAAP · Production"` và hỗ trợ CSV + lịch sử + PDF; trong khi [PRODUCT.md](file:///d:/KiCuoiCung/DATN/financial_distress/PRODUCT.md) trước đó ghi là màn hình nghiên cứu không nhận CSV/không lưu lịch sử. Kế hoạch giữ nguyên toàn bộ chức năng đã chạy thật ở backend/frontend, đồng thời giữ ranh giới nghiêm ngặt `US GAAP · dataset_native` và cảnh báo “điểm chưa hiệu chuẩn xác suất phá sản”.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Chuẩn hóa thiết kế:** Giữ nguyên cặp màu tách biệt Xanh cổ vịt (`--bk-decrease: #0c756e` / dark `#70c7b6`) và Đất nung cháy (`--bk-increase: #9f4d24` / dark `#eda46f`); loại bỏ `radial-gradient` và bóng nghỉ `.bk-card`; chuyển toàn bộ biểu đồ sang `ChartContainer` + `IBM Plex Mono` `tabular-nums` + `useChartPointer`, và bảng về chuẩn `DataTable` / `.desk-table`.
  - **Tab Đơn lẻ:** Giữ bố cục 2 cột, đồng bộ hóa `BankruptcyScore`, `AltmanUSPanel` (thêm thước đo vùng Nguy hiểm `< 1,81` / Xám / An toàn `> 2,99` và waterfall đóng góp 5 thành phần Altman Z 1968), `BankruptcyFactors` (SHAP + waterfall), và nâng khối `EvaluationDisclosure` thêm biểu đồ nhỏ đối chiếu AP/Recall theo năm mục tiêu (`metrics.by_target_year`).
  - **Tab Lô CSV:** Bổ sung dải KPI tóm tắt kết quả lô (Thành công / Lỗi / Vượt ngưỡng ML / Vùng nguy hiểm Altman Z / Trái chiều ML vs Altman Z), biểu đồ phân tán nhỏ của lô vừa chấm, và nút **Tải CSV kết quả lô**.
  - **Tab Lịch sử:** Hiển thị đầy đủ `BankruptcyScore`, `BankruptcyFactors` (SHAP), `AltmanUSPanel` và bảng đầu vào X1–X18 khi chọn “Chi tiết” một hồ sơ đã lưu; bổ sung bộ lọc nhanh theo trạng thái vượt ngưỡng.
- **Đối chiếu dữ liệu:**
  - *Sẵn có 100%:* Toàn bộ `/api/v1/bankruptcy/model-info`, `/predict`, `/predict/batch`, `/assessments`, `/assessments/{id}` đã đủ dữ liệu cho mọi nâng cấp trên. **Không cần sửa backend cho trang này.**

---

### Cụm 3 — Theo dõi, Cảnh báo & Báo cáo *(Đợt 3)*

#### 3.1. Danh sách theo dõi (`/watchlists`, `/watchlists/:id` — [watchlists.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/watchlists.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Trang danh mục `/watchlists` chỉ hiện 4 cột (`Tên`, `Mô tả`, `Chủ sở hữu`, `Ngày tạo`) — **không cho thấy mỗi danh sách có bao nhiêu doanh nghiệp, bao nhiêu mã rủi ro Cao, hay bao nhiêu cảnh báo chưa đọc**.
  - Trang chi tiết `/watchlists/:id` chỉ là bảng thuần, thiếu dải tóm tắt sức khỏe danh mục theo dõi (cơ cấu Thấp/TB/Cao, số mã tăng rủi ro kể từ lần xem trước, số mã đang ở trạng thái “Cần xem xét” / “Mới”), và thiếu Sparkline 5 năm cho từng mã.
  - Khi thêm doanh nghiệp vào danh sách (`ItemForm`), người dùng phải tự gõ chính xác mã chứng khoán vào ô text trần thay vì chọn qua hộp gợi ý tìm mã (`CompareSearch` pattern).
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Trang danh mục (`/watchlists`):** Hiển thị thêm trên từng dòng danh sách: **Số lượng doanh nghiệp**, **Thanh cơ cấu nhỏ Thấp/TB/Cao**, và **Số cảnh báo mới** để chuyên viên biết cần mở danh sách nào trước.
  - **Trang chi tiết (`/watchlists/:id`):**
    - **Lớp 1:** Dải KPI đầu danh sách (Tổng số mã, Số mã Rủi ro cao, Số mã tăng điểm từ mốc đã xem, Số cảnh báo mới chưa đọc) + thanh tiến độ cơ cấu rủi ro của danh sách.
    - **Lớp 2:** Bổ sung cột **Sparkline 5 năm** trong bảng theo dõi, làm nổi bật chuyển bậc rủi ro (`TB → Cao`), và trực quan hóa phần “Thay đổi từ một ngày” thành **Biểu đồ cột biến động điểm (Delta Bar)** của các mã có thay đổi.
    - **Lớp 3:** Bộ lọc nhanh theo Mức rủi ro / Trạng thái xử lý (`new`, `under_review`, `monitoring`, `resolved`), hộp tìm chọn mã có autocomplete khi thêm mã mới, chọn 2–4 mã gửi thẳng sang `#/compare`, và giữ nguyên nút `Đánh dấu đã xem` + `Xuất Excel`.
- **Đối chiếu dữ liệu:**
  - *Cần mở rộng Backend:*
    - Mở rộng `WatchlistSummary` (`GET /api/v1/watchlists`) thêm `item_count`, `high_risk_count`, `medium_risk_count`, `low_risk_count`, `unread_alert_count` (tính từ 1 query gộp `watchlist_items` + `scores` + `alerts`).
    - Mở rộng `WatchlistItemDetail` (`GET /api/v1/watchlists/{id}`) thêm `recent_scores: list[{year, score}]` (5 năm gần nhất) để vẽ Sparkline mà không gọi thêm request nào.

#### 3.2. Cảnh báo (`/alerts` — [alerts.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/alerts.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Không có **dải KPI tổng quan hộp thư** (tổng chưa đọc, tổng chưa xử lý, số cảnh báo Nghiêm trọng `critical`, số quy tắc đang bật) — người dùng phải bấm từng tab mới biết có bao nhiêu việc tồn đọng.
  - Dữ liệu bằng chứng trong `payload` (điểm hiện tại, điểm năm trước, delta, ngưỡng) bị ẩn hoàn toàn sau nút kính lúp mở modal `AlertDetail` — chuyên viên không thể quét nhanh mức độ nghiêm trọng ngay trên dòng bảng.
  - Bộ lọc hộp thư chưa khai thác tham số `date_from` / `date_to` đã có sẵn trên `InboxFilters` của backend! Và cột “Phạm vi” ở bảng Quy tắc chỉ hiển thị `Danh sách #3` thay vì tên thật của danh sách theo dõi.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1 (Tình trạng):** Dải 4 thẻ KPI nhỏ đầu trang: **Chưa xử lý**, **Nghiêm trọng (`critical`) chưa xử lý**, **Chưa đọc**, và **Quy tắc đang bật** — mỗi thẻ bấm vào lọc thẳng hộp thư.
  - **Lớp 2 (Nguyên nhân ngay trên bảng):** Thêm cột **Tóm tắt bằng chứng** ngay trong bảng hộp thư đọc từ `payload` (ví dụ: `0,412 (+0,185) · Ngưỡng 0,200 · Năm 2024`), và nâng modal `AlertDetail` có thanh thước đo trực quan điểm hiện tại so với ngưỡng quy tắc + liên kết mở thẳng hồ sơ doanh nghiệp ở đúng `fiscal_year`.
  - **Lớp 3 (Hành động):** Bổ sung bộ lọc khoảng ngày (`Từ ngày` – `Đến ngày`, đã có sẵn ở backend!), hiển thị tên thật danh sách theo dõi trong bảng Quy tắc (tra cứu từ `/api/v1/watchlists`), và làm rõ điều kiện từng quy tắc bằng nhãn tiếng Việt (`Điểm ≥ 0,200`, `Tăng ≥ 0,100`).
- **Đối chiếu dữ liệu:**
  - *Sẵn có:* `GET /api/v1/alerts` (đã hỗ trợ `date_from`, `date_to`, `severity`, `is_read`, `unresolved`), `payload` đã có đầy đủ số liệu bằng chứng.
  - *Cần mở rộng Backend:* Thêm endpoint gọn `GET /api/v1/alerts/summary` trả về `{ total, unread, unresolved, critical_unresolved, warning_unresolved, info_unresolved, active_rules }` (1 query `COUNT + CASE` trên bảng `alerts` & `alert_rules` trong phạm vi quyền user hiện tại).

#### 3.3. Báo cáo (`/reports` — [reports.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/reports.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Chỉ có 1 bảng liệt kê đơn điệu tất cả báo cáo không có bộ lọc theo loại (`Hồ sơ doanh nghiệp`, `Sàng lọc`, `Danh sách theo dõi`, `Phá sản US`) hay tìm kiếm theo mã/tên đối tượng.
  - Thiếu dải tóm tắt nhanh số lượng báo cáo theo loại và tình trạng tệp còn khả dụng trên máy chủ (`file_available`).
  - Lối dẫn tạo báo cáo mới ở cuối trang chỉ có 2 link chữ rời (`Tìm doanh nghiệp`, `Sàng lọc`), thiếu lối dẫn tới Watchlist và Phá sản US.
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1:** Dải tóm tắt gọn (Tổng số báo cáo đã tạo, phân bổ theo PDF / Excel, số tệp sẵn sàng tải) + `Segmented` lọc theo loại báo cáo và ô tìm nhanh theo mã chứng khoán / tên hồ sơ (lọc tức thì trên client từ danh sách trả về).
  - **Lớp 2:** Nhãn loại tệp & phiên bản mô hình rõ ràng, cảnh báo trực quan khi `file_available = false`.
  - **Lớp 3:** Cụm thao tác nhanh gọn ở đầu trang dẫn thẳng tới 4 luồng xuất báo cáo (`Hồ sơ DN · PDF`, `Sàng lọc · Excel`, `Danh sách theo dõi · Excel`, `Phá sản US · PDF`) và liên kết bấm trực tiếp trên cột Đối tượng để quay lại đúng hồ sơ doanh nghiệp hoặc danh sách nguồn.
- **Đối chiếu dữ liệu:**
  - *Sẵn có 100%:* `GET /api/v1/reports` đã có `report_type`, `ticker`, `fiscal_year`, `watchlist_id`, `assessment_id`, `display_name`, `model_version`, `file_available`, `created_at`. **Không cần sửa backend cho trang này.**

---

### Cụm 4 — Quản trị Hệ thống & Rủi ro Mô hình *(Đợt 3)*

#### 4.1. Quản trị (`/admin` — [admin.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/pages/admin.tsx))
- **Điểm yếu UX/UI hiện tại:**
  - Tab **Mô hình và tác vụ**: Bảng `Phiên bản mô hình` chỉ hiển thị `Phiên bản`, `Họ mô hình`, `Giai đoạn`, `Ngưỡng`, `Huấn luyện` — **bỏ phí hoàn toàn trường `metrics` JSON** (`ROC_AUC`, `AP`, `precision`, `recall`, `F2`, `confusion_matrix`) mà `GET /api/v1/admin/model-versions` đã trả về! Admin không thể so sánh chất lượng giữa bản `production` và bản `staging` ngay trên giao diện trước khi bấm `Đưa lên production` hay `Quay lại`.
  - Khu vực `Chấm điểm theo lô` trả bảng kết quả số thuần (`scored`, `skipped`, `ineligible_entity`, `errors`, `alerts_created`) nhưng không có thanh tỷ trọng trực quan hóa tỷ lệ chấm thành công / bỏ qua / ngoài phạm vi / lỗi.
  - Tab **Tài khoản** và **Nhật ký**: thiếu thanh đếm tóm tắt (tổng tài khoản đang hoạt động theo vai trò `admin / analyst / viewer`), và bảng Nhật ký thiếu bộ lọc nhanh `entity_type` (dù `AuditFilters` ở backend đã hỗ trợ sẵn!).
- **Nâng cấp kể chuyện dữ liệu 3 lớp:**
  - **Lớp 1:** Dải thẻ trạng thái mô hình đang chạy `Production` cho cả 2 họ (`Kiệt quệ VN` và `Phá sản US`: phiên bản, ngưỡng, ngày huấn luyện, AP / ROC-AUC / Recall), giúp Admin nhìn thấy tình trạng hệ thống ngay khi mở trang.
  - **Lớp 2:**
    - Thêm ngăn mở rộng hoặc **Biểu đồ cột nhóm đối chiếu chỉ số kiểm định (`AP`, `ROC-AUC`, `Precision`, `Recall`, `F2`)** giữa các phiên bản trong cùng họ mô hình từ `row.metrics` đã có sẵn, kèm chi tiết `artifact_sha256` và số đặc trưng.
    - Trực quan hóa kết quả tác vụ chấm điểm theo lô bằng **Thanh phân bổ ngang (`stack-bar`)** thể hiện tỷ lệ `Đã chấm / Bỏ qua / Ngoài phạm vi / Lỗi`.
    - Tab Tài khoản thêm thanh tóm tắt phân bổ theo vai trò; Tab Nhật ký thêm bộ lọc `Đối tượng (entity_type)` có sẵn ở backend và trình xem payload định dạng gọn dễ đọc.
  - **Lớp 3:** Giữ nguyên toàn bộ luồng an toàn hiện có (chế độ Shadow, xác nhận Promote / Rollback, tự đăng xuất khi hạ quyền chính mình).
- **Đối chiếu dữ liệu:**
  - *Sẵn có 100%:* `/api/v1/admin/model-versions` (đã có `metrics`, `feature_names`, `artifact_sha256`, `threshold`), `/jobs/{task_id}`, `/users`, `/audit-logs` (đã có `entity_type`). **Không cần sửa backend cho trang này.**

---

## 3. Bảng đối chiếu dữ liệu tổng hợp (Data Reconciliation Matrix)

### Nhóm A — Dùng ngay API hiện có (không cần thay đổi Backend)

| Màn hình | Thành phần / Biểu đồ nâng cấp | API & trường hiện có |
|---|---|---|
| **Thị trường (`/analytics`)** | Cơ cấu 3 mức rủi ro theo năm (`Stacked Bar/Area`) | `GET /api/v1/analytics/market` → `timeline[].{low, medium, high}` |
| **Thị trường (`/analytics`)** | Đếm đồng thuận vs trái chiều ML & Altman Z″ | `GET /api/v1/analytics/market` → `companies[].{risk_level, altman_zone}` |
| **Hồ sơ DN (`/companies/:ticker`)** | Biểu đồ thanh phân kỳ yếu tố đóng góp (`FactorDivergingChart`) | `GET /api/v1/companies/{ticker}/score-breakdown` → `contributions[].{feature, contribution}` |
| **Hồ sơ DN (`/companies/:ticker`)** | Biểu đồ định vị so với Trung vị & Bách phân vị nhóm (`PeerPositionPlot`) | `GET /api/v1/companies/{ticker}/peers` → `metrics[k].{value, peer_median, peer_average, percentile}` & `score` |
| **Hồ sơ DN (`/companies/:ticker`)** | Biểu đồ EBIT vs Chi phí lãi vay & Biên lợi nhuận nhiều năm | `GET /api/v1/analytics/companies/{ticker}` → `years[].financials.{ebit, interest_expense, gross_profit, net_income, revenue}` |
| **So sánh (`/compare`)** | Biểu đồ xu hướng đa đường 2–4 mã (5–10 năm) & cột nhóm tỷ số + hàng Altman/NĐ155 | `GET /api/v1/analytics/companies/{ticker}?years=20` → `years[]`, `regulatory` |
| **Dự báo số liệu (`/scoring`)** | Thước đo điểm vs ngưỡng, `FactorDivergingChart`, bảng biến động tỷ số `t` vs `t−1` | `POST /api/v1/inference/predict/statements` & `/predict/company-ratios` → `scoring.{score, threshold_used, feature_contributions}`, `features` |
| **Phá sản US (`/bankruptcy`)** | Đồng bộ `ChartContainer`, đầy đủ biểu đồ SHAP/Score trong tab Lịch sử, tóm tắt lô CSV, biểu đồ `by_target_year` | `GET /api/v1/bankruptcy/model-info`, `POST /predict/batch`, `GET /assessments/{id}` |
| **Báo cáo (`/reports`)** | Dải tóm tắt loại tệp, lọc theo loại & tìm nhanh đối tượng | `GET /api/v1/reports` |
| **Quản trị (`/admin`)** | Thẻ trạng thái Production 2 họ, biểu đồ so sánh `metrics` giữa các model version, lọc `entity_type` nhật ký | `GET /api/v1/admin/model-versions`, `GET /api/v1/admin/audit-logs` |

### Nhóm B — Cần bổ sung / mở rộng ở `backend/app/modules/*` *(100% tính từ DB thật)*

| STT | Module Backend | Endpoint / Schema mở rộng | Nguồn dữ liệu thật (DB) | Phục vụ trực quan hóa |
|---|---|---|---|---|
| **B1** | `portfolio` | Mở rộng `TrendPoint` trong `GET /api/v1/portfolio/trend`: thêm `low_risk_count`, `medium_risk_count` | `scores` (`annual_scores` đã đếm đủ 3 bậc, hiện chỉ xuất `high`) | Biểu đồ cơ cấu 3 mức rủi ro theo năm ở Tổng quan |
| **B2** | `portfolio` | Thêm `GET /api/v1/portfolio/transitions?year=&same_basis=true` + thêm `previous_risk_level` vào `Mover` | `scores` (`annual_scores(year-1, year)` join theo `company_id`) | Ma trận chuyển dịch 3×3 (Risk Migration Matrix) & cột chuyển bậc trong bảng Movers |
| **B3** | `analytics` | Mở rộng `MarketAnalytics` thêm `ml_threshold`, `model_version`; mở rộng `CompanyFinancialYear` thêm `threshold`, `current_interest_shortfall` | `scores.threshold`, `scores.current_interest_shortfall`, `active_production_version` | Đường ngưỡng ngang Quadrant (ML vs Altman Z″), mốc ngưỡng Histogram, dải vùng Thấp/TB/Cao & cờ thiếu hụt lãi vay trên Hồ sơ DN & So sánh |
| **B4** | `companies` | Mở rộng `GET /api/v1/companies` (hỗ trợ `risk_level`, `sort_by`, trả `latest_year`, `latest_score`, `previous_score`, `score_delta`, `risk_level`, `entity_type`, `recent_scores` 5 năm); mở rộng `PeerCompany` thêm `score`, `risk_level` | `companies` + `scores` + `financial_features` (window SQL 1 lần, không N+1) | Bảng Danh mục doanh nghiệp có KPI, lọc mức rủi ro & Sparkline 5 năm; danh sách Peer có huy hiệu rủi ro |
| **B5** | `screening` | Mở rộng `ScreeningCompany` thêm `previous_score`, `score_delta`, `recent_scores` (tối đa 5 năm); mở rộng `RankingPage` thêm `summary` (`low`, `medium`, `high`, `unscored`) | `scores` + `financial_features` trong cùng universe | Dải tóm tắt tập lọc + Sparkline 5 năm & YoY trong bảng Sàng lọc |
| **B6** | `watchlist` | Mở rộng `WatchlistSummary` thêm `item_count`, `high_risk_count`, `medium_risk_count`, `low_risk_count`, `unread_alert_count`; mở rộng `WatchlistItemDetail` thêm `recent_scores` (5 năm) | `watchlist_items` + `scores` + `alerts` | Trang danh mục Watchlist có chỉ số sức khỏe & cảnh báo; bảng chi tiết có Sparkline 5 năm |
| **B7** | `alerts` | Thêm `GET /api/v1/alerts/summary` trả `{ total, unread, unresolved, critical_unresolved, warning_unresolved, info_unresolved, active_rules }` | `alerts` + `alert_rules` (đúng phạm vi quyền user hiện tại) | Dải KPI đầu hộp thư Cảnh báo & số cảnh báo chưa xử lý ở Tổng quan |

> [!NOTE]
> Mọi thay đổi ở Nhóm B đều giữ tương thích ngược (thêm trường mới có default hoặc thêm endpoint mới), đi kèm unit/integration test `pytest` cho từng module, và cập nhật đồng bộ [generated-api.ts](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/lib/generated-api.ts) từ OpenAPI trước khi nối FE.

### Nhóm C — Không khả thi do dữ liệu gốc không có *(Tuyệt đối KHÔNG bịa)*

| Hạng mục / Biểu đồ | Lý do xác minh từ mã nguồn & dữ liệu gốc | Cách xử lý UX trung thực |
|---|---|---|
| **Phân tích theo ngành nghề chuẩn (ICB / GICS Sector Heatmap & Trung vị ngành)** | [load_universe.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/db/load_universe.py) xác nhận nguồn parquet chỉ chứa `ticker`, `year`, `exchange`, `item_code`, `value`, **không có trường ngành nghề**. Hiện `/portfolio/sector-heatmap` luôn fallback sang `size_bucket` và `PeerComparison.industry` là `null`. | Loại bỏ tùy chọn “Theo ngành” gây nhầm lẫn khi dữ liệu ngành trống; dùng **Sàn (HOSE/HNX)** và **Nhóm quy mô tài sản (Nhỏ / Trung bình / Lớn)** kèm chú thích minh bạch. Tự động hiện lại nếu tương lai nạp thêm dữ liệu ngành vào `feature_data.industry`. |
| **Biểu đồ giá cổ phiếu, vốn hóa thị trường, P/E, P/B, thanh khoản intraday (HOSE/HNX)** | Dataset gốc chỉ là báo cáo tài chính thường niên bằng VND ([PRODUCT.md](file:///d:/KiCuoiCung/DATN/financial_distress/PRODUCT.md), [analytics/schemas.py](file:///d:/KiCuoiCung/DATN/financial_distress/backend/app/modules/analytics/schemas.py)). | Tuyệt đối không vẽ giá cổ phiếu hay chỉ số định giá thị trường; tập trung hoàn toàn vào chỉ tiêu BCTC năm, tỷ số tín dụng và Altman Z″ (dùng vốn chủ sổ sách). |
| **Xu hướng theo quý (Q1–Q4) hoặc mốc ngày công bố BCTC** | `DataProvenance.frequency = "annual"`; `run_summary.json` ghi rõ *"retrospective fiscal-year study, no publication dates"*. | Toàn bộ trục thời gian hiển thị theo **Năm tài chính**, kèm ghi chú rõ kỳ báo cáo năm. |
| **Ngày vỡ nợ / ngày nộp đơn phá sản thực tế của doanh nghiệp VN** | `run_summary.json` xác nhận nhãn kiệt quệ là accounting proxy (EBIT < chi phí lãi vay 2 năm liên tiếp), không có dữ liệu vỡ nợ thực tế hay ngày hủy niêm yết. | Không dùng từ ngữ “xác suất phá sản” hay vẽ timeline sự kiện vỡ nợ VN; giữ đúng thuật ngữ “tín hiệu kiệt quệ tài chính (proxy kế toán)” và “cảnh báo theo Nghị định 155/2020/NĐ-CP”. |
| **Chuỗi lịch sử nhiều năm tự động cho doanh nghiệp US (`#/bankruptcy`)** | Contract `dataset_native` chấm độc lập 1 năm (`X1–X18`), không có kho BCTC đa năm của doanh nghiệp US. | Chỉ hiển thị lịch sử từ các hồ sơ do người dùng tự chấm và lưu trong `bankruptcy_assessments`. |

---

## 4. Bộ thành phần Trực quan hóa dùng chung đề xuất

Tất cả xây dựng trên `ChartContainer` ([chart.tsx](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/components/ui/chart.tsx)) + Recharts + token CSS trong [DESIGN.md](file:///d:/KiCuoiCung/DATN/financial_distress/DESIGN.md) (`isAnimationActive={false}`, `IBM Plex Mono` `tabular-nums`, `accessibilityLayer`, `useChartPointer`, tương thích cả Light/Dark):

1. **`ScoreGaugeTrack`**: Thước đo tuyến tính `0 → 1` hiển thị 3 vùng Thấp / Trung bình / Cao, vạch `threshold/2` và `threshold`, con trỏ điểm hiện tại và nhãn khoảng cách tới ngưỡng (dùng ở Hồ sơ DN, Scoring, AlertDetail; và biến thể màu riêng cho Bankruptcy).
2. **`FactorDivergingChart`**: Biểu đồ cột ngang phân kỳ 2 chiều (tăng điểm `--risk-high` sang phải, giảm điểm `--risk-low` sang trái) với số liệu đóng góp `tabular-nums`, chế độ Top 8 / Tất cả và bảng `<details>` đối chiếu.
3. **`RiskBandStackedTrend`**: Biểu đồ cột/miền chồng 3 mức rủi ro (Thấp / Trung bình / Cao) theo năm tài chính kèm tooltip số lượng + tỷ trọng `%`.
4. **`RiskMigrationMatrix`**: Bảng ma trận 3×3 tương tác chuyển dịch mức rủi ro giữa năm `t−1` và `t` (tô sắc độ nhẹ theo tỷ trọng, nhấn mạnh ô tăng rủi ro và ô cải thiện, hỗ trợ click drill-down sang Sàng lọc).
5. **`PeerPositionPlot`**: Thanh định vị ngang bách phân vị `0% → 100%` so sánh giá trị doanh nghiệp với `Trung vị nhóm (P50)` và `Trung bình nhóm` trên nhiều chỉ số tài chính.
6. **`ScoreSparkline`**: Đồ thị mini gọn (`76×24px`, không trục, có chấm cuối mã màu theo `risk_level` và `aria-label` chi tiết) dùng trong bảng Danh mục DN, Sàng lọc và Watchlist.
7. **`QuadrantScatter`**: Nâng cấp từ `ScoreScatter` bổ sung đường ngang `ml_threshold`, nhãn 4 góc phần tư và bộ lọc nhanh theo từng vùng đối chiếu.
8. **`MultiCompanyTrendChart`**: Biểu đồ đa đường tối đa 4 mã với bảng màu phân biệt rõ ở cả sáng/tối (`--chart-line`, `--chart-blue`, `--chart-amber`, `--risk-high`), dùng trên trang So sánh.

---

## 5. Lộ trình triển khai 3 Đợt & Cổng kiểm chứng

### Đợt 1 — Phân tích Thị trường & Hồ sơ Doanh nghiệp *(Giá trị phân tích cao nhất)*
- **Backend:** Triển khai **B1, B2, B3, B4** + unit/regression tests (`pytest`) + cập nhật [generated-api.ts](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/lib/generated-api.ts).
- **Frontend:** Xây dựng các chart nền (`ScoreGaugeTrack`, `FactorDivergingChart`, `RiskBandStackedTrend`, `RiskMigrationMatrix`, `PeerPositionPlot`, `ScoreSparkline`, `QuadrantScatter`), sau đó nâng cấp 4 màn hình: **Tổng quan**, **Thị trường**, **Danh mục Doanh nghiệp**, **Hồ sơ Doanh nghiệp**.
- **Kiểm chứng Đợt 1:** `pytest` backend tương ứng + `npm test` + `npm run build` + kiểm tra trực quan Sáng/Tối & Responsive.

### Đợt 2 — Sàng lọc, So sánh, Chấm điểm & Phá sản US
- **Backend:** Triển khai **B5** (Screening Sparkline + summary) + `pytest` + cập nhật [generated-api.ts](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/lib/generated-api.ts).
- **Frontend:** Xây dựng `MultiCompanyTrendChart`, nâng cấp **Sàng lọc**, **So sánh**, **Dự báo từ số liệu (`/scoring`)**, và chuẩn hóa **Phá sản US (`/bankruptcy`)** về chuẩn `ChartContainer` + `DESIGN.md` (giữ màu tách biệt `#0c756e` / `#9f4d24`, khôi phục đầy đủ biểu đồ ở tab Lịch sử & tóm tắt lô CSV).
- **Kiểm chứng Đợt 2:** `pytest` backend + `npm test` + `npm run build` + kiểm tra trực quan Sáng/Tối.

### Đợt 3 — Giám sát, Báo cáo & Quản trị
- **Backend:** Triển khai **B6, B7** (Watchlist summary/sparklines + Alerts summary) + `pytest` + cập nhật [generated-api.ts](file:///d:/KiCuoiCung/DATN/financial_distress/frontend/src/lib/generated-api.ts).
- **Frontend:** Nâng cấp **Danh sách theo dõi**, **Cảnh báo**, **Báo cáo**, và **Quản trị** (biểu đồ so sánh chỉ số kiểm định các model version + phân bổ kết quả batch job + bộ lọc `entity_type`).
- **Kiểm chứng Đợt 3:** Toàn bộ `pytest` liên quan + `npm test` + `npm run build` + kiểm tra cuối cùng về ngôn ngữ tiếng Việt chuẩn tài chính, `tabular-nums`, keyboard accessibility và ranh giới mô hình.

---

## 6. Điểm cần xác nhận trước khi triển khai
1. **Phạm vi Backend (B1–B7):** Bạn đồng ý triển khai đủ 7 phần mở rộng backend ở Nhóm B (kèm `pytest` và cập nhật `generated-api.ts`) chia theo 3 đợt như trên?
2. **Đồng bộ `PRODUCT.md` cho phân hệ Phá sản US:** Hiện code thật của `#/bankruptcy` đã có đủ chấm lô CSV (≤ 200 hồ sơ), lưu lịch sử (`bankruptcy_assessments`), đối chứng Altman Z (1968) và xuất PDF — rộng hơn mô tả cũ trong [PRODUCT.md](file:///d:/KiCuoiCung/DATN/financial_distress/PRODUCT.md#L34). Bạn xác nhận giữ nguyên toàn bộ năng lực hiện có này và chỉ chuẩn hóa giao diện + bảo toàn cảnh báo “điểm chưa hiệu chuẩn / US GAAP”?
3. **Thứ tự bắt đầu:** Nếu duyệt kế hoạch, ta sẽ bắt đầu ngay **Đợt 1** (Backend B1–B4 + 4 màn hình Tổng quan, Thị trường, Danh mục DN, Hồ sơ DN).
