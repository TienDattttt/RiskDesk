---
name: RiskDesk
description: Hệ thống thiết kế Operate mode cho không gian phân tích tài chính doanh nghiệp và sàng lọc rủi ro kiệt quệ HOSE/HNX.
colors:
  accent: "#255b44"
  button-accent: "#254f3d"
  button-hover: "#1b3e30"
  accent-soft: "#e3ede2"
  on-accent: "#f8fcf7"
  chart-line: "#327454"
  spotlight-surface: "#203d33"
  spotlight-surface-dark: "#254336"
  spotlight-secondary: "#315045"
  spotlight-line: "#49665a"
  spotlight-text: "#f6faf5"
  spotlight-muted: "#d0e1d5"
  risk-low: "#3d785d"
  positive: "#2b654b"
  low-soft: "#e3f1e8"
  risk-medium: "#8b5a17"
  medium-soft: "#f7edda"
  risk-high: "#b15157"
  negative: "#9a3740"
  high-soft: "#fae9e8"
  chart-blue: "#386b95"
  chart-amber: "#945d1c"
  chart-guide: "#728779"
  heat-color: "#bc5a4d"
  bk-decrease: "#0c756e"
  bk-increase: "#9f4d24"
  shell: "#f0f2ec"
  canvas: "#f8f9f5"
  surface: "#ffffff"
  secondary: "#f1f4ee"
  hover: "#edf2ea"
  line: "#dfe5dc"
  line-strong: "#a9b8ac"
  grid: "#dbe5dd"
  text: "#202a24"
  muted: "#536359"
  faint: "#627168"
  dark-shell: "#171c19"
  dark-canvas: "#1b211d"
  dark-surface: "#222b25"
  dark-secondary: "#29352e"
  dark-hover: "#2d3b33"
  dark-line: "#36443c"
  dark-line-strong: "#62786a"
  dark-grid: "#3a4c42"
  dark-text: "#f0f4ee"
  dark-muted: "#bdc9bf"
  dark-faint: "#a4b4aa"
  dark-accent: "#a9d2b3"
  dark-chart-line: "#97c9a3"
  dark-accent-soft: "#2e4738"
  dark-button-accent: "#aaccae"
  dark-button-hover: "#bddabf"
  dark-on-accent: "#1b3627"
  dark-risk-low: "#8bc6a0"
  dark-risk-medium: "#e7c98b"
  dark-risk-high: "#e7a097"
  dark-low-soft: "#2c4237"
  dark-medium-soft: "#423a2a"
  dark-high-soft: "#443133"
  dark-positive: "#a4d3b2"
  dark-negative: "#f2aba4"
  dark-chart-blue: "#91badc"
  dark-chart-amber: "#e5be7e"
  dark-chart-guide: "#85998d"
  dark-heat-color: "#9c4a43"
  dark-bk-decrease: "#70c7b6"
  dark-bk-increase: "#eda46f"
typography:
  display:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "43px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.04em"
    fontFeature: "tnum"
  headline:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "33px"
    fontWeight: 700
    lineHeight: 1.17
    letterSpacing: "-0.038em"
  title:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.35
    letterSpacing: "-0.025em"
  stat:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
    fontSize: "19px"
    fontWeight: 500
    lineHeight: 1.3
    letterSpacing: "0em"
    fontFeature: "tnum"
  body:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "0em"
  body-compact:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.5
    letterSpacing: "0em"
  label:
    fontFamily: "Be Vietnam Pro, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0em"
  mono:
    fontFamily: "IBM Plex Mono, ui-monospace, monospace"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0em"
    fontFeature: "tnum"
rounded:
  xs: "4px"
  sm: "5px"
  md: "6px"
  input: "7px"
  control: "8px"
  brand: "10px"
  panel: "15px"
  shell: "16px"
  full: "9999px"
spacing:
  xxs: "4px"
  xs: "8px"
  sm: "12px"
  md: "15px"
  lg: "18px"
  panel-x: "20px"
  page-x: "24px"
components:
  button-primary:
    backgroundColor: "{colors.button-accent}"
    textColor: "{colors.on-accent}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.control}"
    padding: "0 11px"
    height: "38px"
  button-primary-hover:
    backgroundColor: "{colors.button-hover}"
    textColor: "{colors.on-accent}"
  button-outline:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.control}"
    padding: "0 11px"
    height: "38px"
  button-outline-hover:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.text}"
  button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.control}"
    padding: "0 10px"
    height: "36px"
  button-ghost-hover:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.text}"
  input-default:
    backgroundColor: "{colors.canvas}"
    textColor: "{colors.text}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.input}"
    padding: "7px 10px"
    height: "37px"
  desk-panel:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.panel}"
    padding: "18px 20px"
  risk-summary-panel:
    backgroundColor: "{colors.spotlight-surface}"
    textColor: "{colors.spotlight-text}"
    rounded: "{rounded.panel}"
    padding: "18px 20px"
  nav-link:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.md}"
    padding: "0 9px"
    height: "38px"
  nav-link-active:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.md}"
    padding: "0 9px"
    height: "38px"
  segmented-item:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "0 8px"
    height: "28px"
  segmented-item-active:
    backgroundColor: "{colors.accent-soft}"
    textColor: "{colors.accent}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "0 8px"
    height: "28px"
  risk-badge-low:
    backgroundColor: "{colors.low-soft}"
    textColor: "{colors.positive}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "1px 6px"
    height: "21px"
  risk-badge-medium:
    backgroundColor: "{colors.medium-soft}"
    textColor: "{colors.risk-medium}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "1px 6px"
    height: "21px"
  risk-badge-high:
    backgroundColor: "{colors.high-soft}"
    textColor: "{colors.negative}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "1px 6px"
    height: "21px"
  table-header-cell:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.faint}"
    typography: "{typography.label}"
    padding: "5px 12px"
    height: "33px"
  table-body-cell:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    typography: "{typography.body-compact}"
    padding: "7px 12px"
    height: "49px"
  chart-tooltip:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    typography: "{typography.label}"
    rounded: "{rounded.control}"
    padding: "9px 11px"
---

# Design System: RiskDesk

## Overview

**Creative North Star: "The Quiet Credit Ledger"**

RiskDesk được xây dựng theo triết lý **Operate mode** dành cho chuyên viên phân tích tín dụng và cổ phiếu theo dõi doanh nghiệp niêm yết trên HOSE và HNX. Giao diện vận hành như một sổ cái thẩm định tín dụng trầm tĩnh: ưu tiên tốc độ quét bảng số liệu dày đặc, độ rõ thứ bậc giữa chỉ số tổng hợp với dữ liệu báo cáo tài chính gốc, và sự minh bạch tuyệt đối về ngưỡng cảnh báo cũng như giới hạn proxy kế toán của mô hình.

Toàn bộ không gian làm việc đặt trên nền sắc độ trung tính pha xanh xô thơm dịu mắt (chế độ sáng) và xanh than trầm (chế độ tối), kết hợp điểm nhấn Xanh thông đậm có kiểm soát. Hệ thống giữ tính kỷ luật, tinh gọn và tức thì trên nền thành phần `shadcn-fintech` (`@base-ui/react` + Tailwind v4 CSS tokens), dùng phông chữ `Be Vietnam Pro` hiển thị chuẩn dấu tiếng Việt đi kèm `IBM Plex Mono` với `tabular-nums` cho toàn bộ con số tài chính và biểu đồ Recharts tắt hoàn toàn hoạt ảnh thừa.

Các yếu tố thẩm mỹ bị bác bỏ dứt khoát gồm: gradient trang trí màu mè, đổ bóng neon, kính mờ (`backdrop-filter: blur`) che lấp số liệu, hoạt ảnh vẽ biểu đồ làm chậm thao tác tra cứu, và việc pha trộn bảng màu nghiên cứu Phá sản doanh nghiệp US vào hệ màu sản xuất HOSE/HNX. Mọi màu sắc, đường viền và chuyển động chỉ tồn tại để truyền đạt trạng thái hoặc dẫn mắt tới dữ liệu thật.

**Key Characteristics:**
- Bố cục Operate mode phẳng mặc định, phân tầng bằng 4 lớp nền trung tính và đường viền hairline `1px`, giữ mật độ bảng biểu và bộ lọc hợp lý cho phiên làm việc kéo dài.
- Hai chế độ Sáng/Tối hoàn chỉnh qua bộ token ngữ nghĩa đồng nhất (`:root` và `:root[data-theme="dark"]`), bổ sung thẻ tổng hợp tương phản đảo ngược nền Xanh thông sâu làm điểm neo KPI.
- Kỷ luật chữ số tài chính tuyệt đối: `IBM Plex Mono` + `tabular-nums` + chuẩn định dạng số `vi-VN` (VND/tỷ đồng, điểm phần trăm `đpt`) cho mọi KPI, cột số, trục biểu đồ và tooltip.
- Biểu đồ Recharts chuẩn hóa trên `ChartContainer`, tắt hoạt ảnh (`isAnimationActive={false}`), hỗ trợ điều hướng mũi tên bàn phím, chuyển đổi thông minh chuột/chạm và luôn đi kèm dữ liệu bảng đối chiếu.
- Tách biệt thị giác rạch ròi giữa không gian kiệt quệ tài chính HOSE/HNX (Xanh thông / Hổ phách / Đỏ thẫm) và phân hệ nghiên cứu Phá sản doanh nghiệp US (`#0c756e` / `#9f4d24`).

## Colors

Bảng màu mang sắc độ tài chính trầm độ bão hòa thấp, pha nền trung tính ánh xanh xô thơm ở chế độ sáng và nền phiến xanh than ở chế độ tối để bảo toàn độ tương phản dài hạn mà không gây chói mắt.

### Primary

Các sắc xanh thông định danh thương hiệu RiskDesk, chỉ dùng cho hành động chính, trạng thái chọn hiện hành, liên kết điều hướng và chuỗi dữ liệu chủ đạo (`frontend/src/styles.css`).

- **Xanh thông đậm — Accent sáng** (`#255b44`, dark `#a9d2b3`): Dùng cho văn bản liên kết, mục điều hướng đang chọn, biểu tượng nhấn, đường viền `focus-visible` (`2px`), con trỏ nhập liệu (`caret-color`) và vạch nhấn `2px` bên trái dòng bảng.
- **Xanh thông nút chính — Button Accent** (`#254f3d`, dark `#aaccae`): Nền nút hành động chính, ô `brand-mark` ở thanh bên và `accent-color` cho checkbox; trạng thái hover chuyển sang **Xanh thông sâu** (`#1b3e30`, dark `#bddabf`) kèm chữ tương phản **Trắng sương** (`#f8fcf7`, dark `#1b3627`).
- **Xanh thông dịu — Accent Soft** (`#e3ede2`, dark `#2e4738`): Nền trạng thái đang chọn của mục thanh bên, nút phân đoạn (`Segmented`), vùng bôi đen văn bản (`::selection`), avatar tài khoản và bảng giới thiệu màn hình đăng nhập.
- **Xanh lục tuyến biểu đồ — Chart Line** (`#327454`, dark `#97c9a3`): Đường dữ liệu chính cho biểu đồ xu hướng tỷ lệ rủi ro cao, chuỗi HOSE, doanh thu/tài sản/dòng tiền kinh doanh và vạch dẫn tọa độ biểu đồ.
- **Xanh thông trầm nổi bật — Spotlight Panel** (light `#203d33`, dark `#254336`; nền phụ `#315045`, đường kẻ `#49665a`, chữ chính `#f6faf5`, chữ phụ `#d0e1d5`): Dành riêng cho thẻ neo tóm tắt phân bố rủi ro, độ phủ dữ liệu năm và cảnh báo Nghị định 155/2020/NĐ-CP; luôn giữ nền tối tương phản cao ở cả hai chế độ sáng và tối để làm điểm tụ thị giác.

### Secondary

Hệ màu ngữ nghĩa mã hóa 3 bậc rủi ro tài chính (Thấp / Trung bình / Cao) và chiều biến động thuận lợi / bất lợi trên không gian HOSE/HNX (`frontend/src/styles.css`).

- **Xanh lục rủi ro thấp & Thuận lợi** (`#3d785d` biểu đồ/thanh tiến độ, `#2b654b` chữ tích cực trên nền **Xanh lá dịu** `#e3f1e8`; dark `#8bc6a0` / `#a4d3b2` trên `#2c4237`): Biểu thị mức rủi ro **Thấp**, vùng an toàn Altman Z″, trạng thái kết nối sẵn sàng, phản hồi thành công và biến động giảm điểm rủi ro (thuận lợi).
- **Hổ phách theo dõi — Rủi ro trung bình** (`#8b5a17` trên nền **Kem hổ phách** `#f7edda`; dark `#e7c98b` trên `#423a2a`): Biểu thị mức rủi ro **Trung bình** (trên nửa ngưỡng cảnh báo), vùng xám Altman Z″, đường ngưỡng tham chiếu trên `HistoryChart` và thông báo phiên làm việc.
- **Đỏ thẫm cảnh báo — Rủi ro cao & Bất lợi** (`#b15157` biểu đồ/thanh tiến độ, `#9a3740` chữ bất lợi/xóa trên nền **Hồng phấn trầm** `#fae9e8`; dark `#e7a097` / `#f2aba4` trên `#443133`): Biểu thị mức rủi ro **Cao** (đạt/vượt ngưỡng), vùng kiệt quệ Altman Z″, biến động tăng rủi ro, trạng thái mất kết nối, hành động xóa và thông báo lỗi.

### Tertiary

Màu phụ chuyên biệt cho biểu đồ đa chuỗi phân tích thị trường (`frontend/src/analytics.css`) và bảng màu tách biệt hoàn toàn cho màn hình nghiên cứu Phá sản doanh nghiệp US (`frontend/src/bankruptcy.css`).

- **Xanh lam đối chiếu — Chart Blue** (`#386b95`, dark `#91badc`): Chuỗi dữ liệu thứ hai trong phân tích thị trường — chỉ số tham chiếu Altman Z″, nhóm sàn HNX, lợi nhuận sau thuế, nợ phải trả, dòng tiền đầu tư và cột tổng kết waterfall.
- **Hổ phách chuỗi ba — Chart Amber** (`#945d1c`, dark `#e5be7e`): Chuỗi dữ liệu thứ ba — EBIT, vốn chủ sở hữu và dòng tiền tài chính.
- **Xám rêu trục dẫn — Chart Guide** (`#728779`, dark `#85998d`): Đường tham chiếu năm đang chọn, trục gốc `y = 0` và đường gióng con trỏ trên các biểu đồ phân tích.
- **Đỏ đất bản đồ nhiệt — Heat Color** (`#bc5a4d`, dark `#9c4a43`): Màu gốc của ma trận nhiệt rủi ro theo sàn và năm, được pha động qua `color-mix(in srgb, var(--heat-color) 8%–48%, var(--surface))` theo đúng tỷ lệ rủi ro cao thực tế.
- **Cặp màu nghiên cứu Phá sản US — Xanh cổ vịt & Đất nung cháy** (`#0c756e` giảm điểm / hành động nghiên cứu và `#9f4d24` tăng điểm / cảnh báo lỗi; dark `#70c7b6` và `#eda46f`): Dành riêng cho `#/bankruptcy` để chuyên viên nhận biết ngay lập tức ranh giới mô hình nghiên cứu `dataset_native`, không nhầm với tín hiệu HOSE/HNX.

### Neutral

Hệ trung tính 4 bậc nền và 3 bậc chữ pha ánh xanh xô thơm nhẹ, gánh toàn bộ cấu trúc phân lớp không gian mà không cần đổ bóng (`frontend/src/styles.css`).

- **Nền khung ngoài — Shell** (`#f0f2ec`, dark `#171c19`): Nền gốc của `html`, thanh bên điều hướng và ngăn kéo di động.
- **Nền vùng làm việc — Canvas** (`#f8f9f5`, dark `#1b211d`): Nền khung nội dung chính lồng bên trong `.workspace-shell`, nền ô nhập liệu, nút tìm nhanh, thẻ sàn (`exchange`) và khung phân đoạn.
- **Nền bề mặt thẻ — Surface** (`#ffffff`, dark `#222b25`): Nền thanh trên cùng cố định (`.topbar`), thẻ nội dung (`.desk-panel`), hộp thoại, tooltip biểu đồ và nút viền.
- **Nền thứ cấp & Tương tác — Secondary / Hover** (`#f1f4ee` / `#edf2ea`, dark `#29352e` / `#2d3b33`): Nền tiêu đề bảng, khối skeleton tải dữ liệu, nhãn phím tắt `kbd`, phản hồi trung tính và trạng thái rê chuột trên dòng bảng/thanh bên.
- **Đường viền & Lưới — Line / Line Strong / Grid** (`#dfe5dc` / `#a9b8ac` / `#dbe5dd`, dark `#36443c` / `#62786a` / `#3a4c42`): Viền hairline `1px` cho khung/thẻ/bảng, viền nhấn khi hover hoặc hộp thoại, và đường lưới ngang nét đứt trên Recharts.
- **Chữ 3 bậc — Text / Muted / Faint** (`#202a24` / `#536359` / `#627168`, dark `#f0f4ee` / `#bdc9bf` / `#a4b4aa`): Bậc chính cho tiêu đề, giá trị KPI và mã chứng khoán; bậc thứ cấp cho mô tả, nội dung ô bảng và nhãn biểu mẫu; bậc mờ cho tiêu đề cột bảng, nhãn nhóm điều hướng, trục biểu đồ và chú thích phụ.

### Named Rules

**The Reserved Signal Rule.** Màu nhấn Xanh thông và bộ 3 màu rủi ro (Thấp / Trung bình / Cao) chỉ được dùng để mã hóa trạng thái mô hình, biến động số liệu, hành động chính và chuỗi biểu đồ — tối đa ≤10% diện tích màn hình thông thường (ngoại trừ thẻ neo Spotlight); tuyệt đối không phủ màu bão hòa lên trạng thái nghỉ hay trang trí nền.

**The Domain Palette Firewall Rule.** Không gian HOSE/HNX sử dụng độc quyền hệ màu Xanh thông / Hổ phách / Đỏ thẫm (`--accent`, `--risk-*`); màn hình nghiên cứu Phá sản doanh nghiệp US (`#/bankruptcy`) giữ nguyên cặp màu Xanh cổ vịt / Đất nung cháy (`--bk-decrease`, `--bk-increase`) để đánh dấu ranh giới dữ liệu `dataset_native` và không bao giờ dùng chéo sang nhau.

**The Dual-Theme Contrast Rule.** Mọi thành phần giao diện và biểu đồ phải tiêu thụ biến CSS ngữ nghĩa từ `:root` / `:root[data-theme="dark"]` (hoặc mapping `@theme inline` của Tailwind v4); không hardcode mã màu trần trong JSX/Recharts khiến chế độ tối bị mất tương phản hoặc chói gắt.

## Typography

**Display Font:** `Be Vietnam Pro` (fallback: `system-ui, sans-serif`)
**Body Font:** `Be Vietnam Pro` (fallback: `system-ui, sans-serif`)
**Label/Mono Font:** `IBM Plex Mono` (fallback: `ui-monospace, monospace`)

**Character:** Bộ chữ kết hợp `Be Vietnam Pro` (nạp đầy đủ subset `latin` và `vietnamese` với 4 độ dày `400`, `500`, `600`, `700` qua `@fontsource/be-vietnam-pro`) mang hình khối rõ nét, dấu thanh tiếng Việt cân đối ở cỡ chữ nhỏ `10px–13px`, ghép cùng `IBM Plex Mono` (`400`, `500` qua `@fontsource/ibm-plex-mono`) khóa thẳng hàng cột số theo `tabular-nums` giúp so sánh hàng trăm mã doanh nghiệp không bị xô lệch.

### Hierarchy

Thang chữ trong không gian làm việc sử dụng kích thước cố định (`px`/`rem`) chặt chẽ kiểu Operate mode, chỉ thu nhỏ theo breakpoint cấu trúc ở màn hình di động (`<= 620px`) thay vì dùng `clamp()` trôi nổi.

- **Display — KPI chủ đạo** (`600`, `43px` trên `.chart-summary > strong`, `46px` trên `.coverage > strong`, `40px` trên `.coverage-readout`; `line-height: 0.95–1`, `letter-spacing: -0.04em`, `tabular-nums`; thu về `38px–42px` dưới `620px`): Dùng cho con số đại diện duy nhất của thẻ tổng quan (tỷ lệ rủi ro cao, tổng số doanh nghiệp có dự báo).
- **Headline — Tiêu đề trang** (`700`, `33px`, `line-height: 1.17`, `letter-spacing: -0.038em`; thu về `28px` dưới `620px`): Tiêu đề `h1` trong `.page-heading`, đi kèm đoạn mô tả `12px` giới hạn độ rộng dòng tối đa `78ch`. Ngoại lệ duy nhất dùng `clamp(29px, 4.1vw, 50px)` (`700`, `-0.045em`) nằm ở tiêu đề giới thiệu màn hình đăng nhập `.login-intro-heading`.
- **Title — Tiêu đề thẻ & hộp thoại** (`700`, `16px` cho `.panel-header h2` và `.brand-text strong`, `17px` cho tiêu đề hộp thoại; `line-height: 1.35`, `letter-spacing: -0.025em`): Định danh từng khối phân tích, bảng dữ liệu hoặc biểu đồ.
- **Stat — Số liệu định lượng vừa** (`500`, `IBM Plex Mono`, `26px` (`1.625rem`) cho điểm dự báo `.risk-readout strong`, `19px` cho `.fact-grid strong` và `.financial-readout dd`, `18px` (`1.125rem`) cho `.company-figures dd`, `tabular-nums`): Điểm dự báo thang 0–1, Altman Z″ và các chỉ tiêu báo cáo tài chính chính.
- **Body — Văn bản chuẩn & UI gọn** (`400`, `13px`, `line-height: 1.55` làm cỡ chữ gốc toàn trang; `12px` cho nội dung bảng, nút bấm, ô nhập liệu, thanh điều hướng và mô tả cảnh báo mô hình giới hạn `60–70ch`): Cân bằng giữa mật độ thông tin tài chính và độ thoáng khi đọc diễn giải rủi ro tiếng Việt.
- **Label & Micro — Nhãn cột, huy hiệu, trục biểu đồ** (`600` ở `11px` cho tiêu đề cột bảng, nút phân đoạn; `400–500` ở `10px–11px` cho mô tả thẻ, chú thích, trục Recharts `IBM Plex Mono`, nhãn nhóm thanh bên, huy hiệu sàn `exchange` và `RiskBadge`): Tạo tầng siêu dữ liệu sắc nét mà không lấn át số liệu chính.

### Named Rules

**The Tabular Figures Rule.** Mọi con số tài chính — điểm dự báo, tỷ lệ phần trăm, chênh lệch `đpt`, số tiền VND/tỷ đồng, số lượng doanh nghiệp, mã chứng khoán, trục biểu đồ, tooltip và ô nhập số liệu — bắt buộc bật `font-variant-numeric: tabular-nums` và ưu tiên `IBM Plex Mono`; mọi cột số trong bảng phải gắn lớp `.numeric` căn phải (`text-align: right`).

**The Vietnamese Number & Diacritic Discipline Rule.** Toàn bộ giao diện và định dạng số tuân thủ chuẩn `vi-VN` (`Intl.NumberFormat('vi-VN')` — dấu chấm hàng nghìn, dấu phẩy thập phân, dấu trừ toán học `−` cho biến động âm, đơn vị `tỷ đồng` / VND cho HOSE/HNX, `đpt` cho chênh lệch phần trăm, `<0,001` / `>0,999` cho biên điểm). Không dùng cỡ chữ `clamp()` cho tiêu đề hay nhãn trong không gian làm việc Operate mode.

## Layout

RiskDesk áp dụng mô hình **Inset Workspace Shell** quen thuộc của công cụ phân tích chuyên nghiệp (`frontend/src/App.tsx`, `frontend/src/styles.css`):

- **Khung tổng thể & Thanh bên thu gọn:** Thanh bên điều hướng đặt bên trái trên nền `--shell` với bề rộng chuẩn `228px` (`14.25rem`), thu gọn thành dải biểu tượng `52px` (`3.25rem`) qua nút bật/tắt hoặc phím tắt `Ctrl+B` / `⌘B` (lưu trạng thái qua cookie `sidebar_state`), và chuyển thành ngăn kéo trượt `Sheet` bề rộng `min(17.5rem, 88vw)` dưới `900px`.
- **Khung nội dung lồng & Thanh trên cùng:** Khối chính `.workspace-shell` nằm lồng trong khung vỏ với khoảng hở `9px 9px 9px 0`, bo góc `16px`, viền `1px solid var(--line)` trên nền `--canvas`. Đầu khung là `.topbar` cố định (`position: sticky; top: 0`, cao tối thiểu `56px`, lề ngang `24px`, nền `--surface`, viền đáy `1px`) chứa nút đóng/mở thanh bên, vạch chia `1px × 20px`, đường dẫn `Breadcrumb`, nút tìm nhanh doanh nghiệp (`Ctrl+K` / `⌘K`) và nút chuyển Sáng/Tối.
- **Vùng nội dung trang & Nhịp khoảng cách:** Khối `.page` có độ rộng tối đa `1632px` căn giữa, đệm `25px 24px 28px`, khoảng cách dọc giữa các tầng là `18px`. Các trang biểu mẫu chuyên sâu thu hẹp độ rộng để dễ đọc: `.scoring-page` tối đa `1060px`, `.bankruptcy-page` tối đa `1360px`, `.login-layout` tối đa `1056px`.
- **Cấu trúc lưới phân tích:**
  - Lưới Tổng quan (`.dashboard-grid`): tỷ lệ bất đối xứng `minmax(0, 2fr) minmax(280px, 1fr)`, khoảng cách `15px` (biểu đồ xu hướng / bảng biến động chiếm 2/3, thẻ phân bố rủi ro / nhóm chiếm 1/3).
  - Lưới Thị trường (`.analytics-lead`, `.analytics-pair`): hàng đầu `minmax(0, 1.8fr) minmax(270px, 1fr)`, hàng dưới chia đôi `1fr 1fr`, `gap: 15px`.
  - Lưới Hồ sơ doanh nghiệp & So sánh (`.company-overview`, `.detail-grid`, `.fact-grid`, `.financial-readout`): tỷ lệ `3fr 2fr` cho tổng quan công ty, `2` cột đều cho chi tiết/biểu đồ phụ (`gap: 16px`), và `4` cột đều cho dãy chỉ số tài chính (`gap: 12px`).
- **Thích ứng cấu trúc bằng Container Queries & Media Breakpoints:** Vùng `#workspace-main` bật `container-type: inline-size` để lưới tự gập theo độ rộng thực khi thanh bên đóng/mở mà không bị vỡ cột:
  - `@container (width < 785px)`: `.dashboard-grid` chuyển về 1 cột; `.group-list` chuyển sang lưới 2 cột.
  - `@container (width < 780px)`: `.analytics-lead` và `.analytics-pair` chuyển về 1 cột.
  - `@container (width < 660px)`: `.page-heading` xếp dọc tiêu đề và cụm hành động; `.detail-grid` về 1 cột.
  - `@container (width < 530px)`: `.financial-readout` từ 4 cột còn 2 cột; chiều cao biểu đồ `.analytics-plot` giảm từ `235px` xuống `203px`.
  - `@media (width < 900px)`: chuyển sang ngăn kéo di động, `.workspace-shell` tràn viền (`margin: 0; border: 0; border-radius: 0`).
  - `@media (max-width: 620px)`: thu gọn đệm trang (`18px 13px 25px`), đệm thẻ (`15px 14px`), thanh trên cùng (`52px`), ẩn nhãn phụ breadcrumb và chữ/phím tắt trong nút tìm nhanh.
  - `@media (max-width: 500px)`: bảng so sánh `.comparison-table` ghim cột chỉ tiêu đầu tiên (`position: sticky; inset-inline-start: 0`) để đối chiếu ngang thuận tiện trên di động.

## Elevation & Depth

Hệ thống áp dụng triết lý **Phẳng mặc định, phân tầng bằng sắc độ nền và đường viền hairline `1px`**. Bốn lớp bề mặt (`--shell` → `--canvas` → `--surface` → `--secondary`) cùng đường viền `1px solid var(--line)` đủ tạo rõ thứ bậc giữa khung điều hướng, nền làm việc, thẻ nội dung và đầu bảng mà không gây rối thị giác. Bóng đổ chỉ xuất hiện rất tiết chế khi phản hồi con trỏ hoặc tách biệt các lớp nổi phủ lên dữ liệu; lớp phủ scrim của hộp thoại và ngăn kéo di động tắt hoàn toàn hiệu ứng mờ nền (`backdrop-filter: none`).

### Shadow Vocabulary

- **Đổ bóng tương tác thẻ (Panel Pointer Hover)** (`box-shadow: 0 4px 12px color-mix(in srgb, var(--text) 7%, transparent)`): Chỉ kích hoạt trong `@media (hover: hover) and (pointer: fine)` khi rê chuột lên `.desk-panel`, đi kèm chuyển sắc viền `color-mix(in srgb, var(--accent) 34%, var(--line))`.
- **Đổ bóng Tooltip biểu đồ (Chart Tooltip)** (`box-shadow: 0 6px 16px #0a211a24`): Tách rõ hộp đọc giá trị `.chart-tooltip` (viền `1px solid var(--line-strong)`) nổi phía trên đường lưới và cột biểu đồ.
- **Đổ bóng Hộp thoại (Workspace Dialog)** (`box-shadow: 0 12px 40px #14291e42`): Nâng hộp thoại tìm kiếm (`Ctrl+K`) và xác nhận thao tác trên lớp scrim đặc mờ `#14211ace` (không `backdrop-filter`).
- **Ghi chú ngoại lệ kế thừa:** `.bk-card` trong `frontend/src/bankruptcy.css` hiện có một lớp bóng rất mảnh ở trạng thái nghỉ (`box-shadow: 0 3px 16px #00000003`) và `.bk-welcome` có dải `radial-gradient` góc phải; các màn hình mới và đợt chuẩn hóa sau không sao chép hai ngoại lệ này.

### Named Rules

**The Flat-By-Default Rule.** Mọi thẻ nội dung, bảng dữ liệu và thanh công cụ đều phẳng hoàn toàn ở trạng thái nghỉ (`box-shadow: none`); ranh giới khối được xác lập bằng chênh lệch sắc độ nền và đường viền `1px solid var(--line)`, chỉ dùng đổ bóng cho phản hồi hover trên con trỏ chính xác hoặc lớp nổi (tooltip, dialog).

**The Crisp Scrim Rule.** Lớp phủ hộp thoại (`#14211ace`) và ngăn kéo di động (`#131d1870`) luôn tắt `backdrop-filter` để chữ số phía dưới không bị nhòe gây nặng khung hình và giữ tốc độ phản hồi tức thì.

## Shapes

Ngôn ngữ hình khối của RiskDesk là các đường bo góc tiết chế, đồng tâm theo cấp bậc phần tử — đủ mềm để giảm sự khô cứng của bảng tài chính nhưng vẫn sắc gọn như biểu mẫu định lượng:

- **Khung vỏ & Thẻ lớn:** Bo góc rộng vừa phải `16px` cho khung lồng `.workspace-shell`, màn hình đăng nhập và thẻ phân hệ nghiên cứu; `15px` cho `.desk-panel` (khớp với `15px 15px 0 0` ở `.topbar` nằm khít trong khung `16px` có viền `1px`).
- **Định danh & Tài khoản:** Bo góc `10px` cho ô biểu trưng `.brand-mark` (`39×39px`) và nút tài khoản chân thanh bên.
- **Điều khiển tương tác & Lớp nổi:** Bo góc `8px` cho nút bấm `.desk-button`, danh sách chọn `SelectField`, khung năm `.year-control`, thanh tìm nhanh `.top-search`, khung `.segmented`, hộp `.chart-tooltip` và ô avatar tài khoản (`31×31px`).
- **Ô nhập liệu & Thông báo:** Bo góc `7px` cho `Input`, `textarea`, ô bản đồ nhiệt `.heatmap-cell` và `.session-notice`.
- **Huy hiệu & Nhãn nhỏ:** Bo góc `6px` cho ô mã `.ticker-mark` (`33×32px`), phản hồi `.feedback`, trạng thái công việc và `.mode-label`; `5px` cho `.risk-badge`, nút con trong `.segmented` và nhãn chênh lệch `.delta`; `4px` cho thẻ sàn `.exchange`, phím tắt `kbd` và đỉnh trên cột biểu đồ (`radius={[4, 4, 0, 0]}`).
- **Ký hiệu chú giải vs Chấm trạng thái:** Ô chú giải biểu đồ `.legend-dot` và `.series-legend i` dùng **hình vuông bo nhẹ** (`7×7px` hoặc `8×8px`, bo góc `2px`); chấm trạng thái kết nối và chấm bên trong `.risk-badge` dùng **hình tròn** (`5×5px` hoặc `6×6px`, bo góc `50%`).
- **Kỹ thuật viền tinh chỉnh:** Thay vì dùng mã màu cứng cho viền huy hiệu, hệ thống pha viền động từ màu chữ hiện hành (`border: 1px solid color-mix(in srgb, currentColor 32%, transparent)` cho `.risk-badge` và `18%` cho `.ticker-mark`), và dùng vạch dọc bên trong `box-shadow: inset 2px 0 var(--accent)` để đánh dấu trang hiện tại hoặc dòng bảng đang được trỏ/focus.

## Components

Hệ thống thành phần tuân theo triết lý **Kỷ luật, tinh gọn và tức thì (Disciplined & Restrained)**: xây trên nền primitive `shadcn-fintech` (`@base-ui/react` + `class-variance-authority` trong `frontend/src/components/ui/*`), biểu tượng thống nhất từ `@phosphor-icons/react` (nét `regular` mặc định, `bold` cho trạng thái đang chọn/mũi tên tăng giảm), kèm web component `ef-loader` (`@refinitiv-ui/elements`) đã gắn biến `--line` và `--accent`. Mọi chuyển trạng thái giữ ở tốc độ nhanh (`--motion-fast: 120ms`, `--motion-medium: 180ms`, `--motion-ease: cubic-bezier(.2, .75, .25, 1)` trong `frontend/src/motion.css`) và bị tắt hoàn toàn khi hệ điều hành bật `prefers-reduced-motion: reduce`.

### Buttons

- **Shape:** Bo góc `8px`, chiều cao tối thiểu `38px` (`.desk-button`), đệm ngang `11px`, khoảng cách biểu tượng–chữ `7px`, cỡ chữ `12px`, không xuống dòng (`white-space: nowrap`). Nút chỉ chứa biểu tượng (`.icon-button`) tối thiểu `36×36px` (`34×34px` trong phân trang).
- **Primary (`variant="default"`):** Nền `--button-accent` (`#254f3d`, dark `#aaccae`), chữ `--on-accent` (`#f8fcf7`, dark `#1b3627`). Khi hover chuyển sang `--button-hover` (`#1b3e30`, dark `#bddabf`).
- **Outline (`variant="outline"`):** Nền `--surface`, viền `1px solid var(--line)`, chữ `--text`. Khi hover chuyển nền `--hover` và viền `--line-strong`.
- **Ghost & Destructive:** Nút `ghost` nền trong suốt, chữ `--muted` chuyển `--text` trên nền `--hover`. Hành động xóa dùng `destructive` hoặc `.remove-button` chữ `--negative`.
- **Hover / Focus / Active / Disabled:** Viền focus bàn phím `2px solid var(--accent)` (`outline-offset: 3px`); phản hồi nhấn nhẹ `translate-y-px` (tự tắt khi `prefers-reduced-motion: reduce`); trạng thái vô hiệu giảm độ mờ `opacity: 0.5`, con trỏ `not-allowed`.
- **Segmented Control (`.segmented`):** Khung nền `--canvas`, viền `1px solid var(--line)`, bo góc `8px`, đệm `3px`. Nút con cao `28px`, bo `5px`, chữ `11px`; mục đang chọn (`aria-pressed="true"`) đổi nền `--accent-soft`, chữ `--accent`, đậm `700`.

### Chips

- **RiskBadge & AltmanZone (`.risk-badge`):** Hình chữ nhật bo góc `5px`, cao tối thiểu `21px`, đệm `1px 6px`, chữ `10px` (`500`), luôn có chấm tròn `5×5px` phía trước để không phụ thuộc duy nhất vào màu sắc, nền mềm theo bậc rủi ro (`--low-soft`, `--medium-soft`, `--high-soft`, `--secondary` khi thiếu điểm) và viền `32% currentColor`.
- **Delta (`.delta`):** Phông `IBM Plex Mono` `tabular-nums`, cỡ `11px` (`500`), kèm mũi tên tăng/giảm `12px` đậm và dấu `+`/`−`. Trong cụm so sánh biểu đồ (`.chart-comparison .delta`), được bọc thêm hộp bo `5px` đệm `3px 6px` với nền `--low-soft` (thuận lợi), `--high-soft` (bất lợi) hoặc `--secondary` (trung tính).
- **Exchange Pill (`.exchange`):** Nhãn sàn `HOSE` / `HNX` phông `IBM Plex Mono` `10px`, đệm `2px 5px`, nền `--canvas`, viền `1px solid var(--line)`, bo góc `4px`.
- **TickerMark (`.ticker-mark`):** Ô đại diện 2 ký tự đầu mã chứng khoán (`33×32px`, bo góc `6px`, `IBM Plex Mono` `10px`) tự phân bổ ổn định vào 5 sắc độ nhẹ (`default` và `shade-1` đến `shade-4`) theo ký tự mã.

### Cards / Containers

- **Desk Panel (`.desk-panel`):** Thẻ chuẩn bọc mọi biểu đồ, biểu mẫu và bảng. Nền `--surface`, viền `1px solid var(--line)`, bo góc `15px`, đệm `18px 20px` (`15px 14px` trên di động), `gap: 15px`, phẳng ở trạng thái nghỉ. Phần đầu `.panel-header` chứa tiêu đề `h2` (`16px`, `700`), mô tả `11px` (`--muted`) và vùng thao tác góc phải (bộ lọc, `Segmented`, chọn năm). Khi chứa phần tử đang nhận `:focus-visible`, viền chuyển sang `35% --accent`.
- **Spotlight Risk Summary Panel (`.risk-summary-panel`):** Biến thể thẻ tương phản cao nền Xanh thông sâu (`#203d33` sáng / `#254336` tối), ghi đè toàn bộ biến cục bộ sang phổ chữ sáng `#f6faf5` và thanh tiến độ `Progress` mảnh `4px` (`--risk-high`, `--risk-medium`, `--risk-low`) cho thẻ Phân bố rủi ro, Độ phủ dữ liệu thị trường và Cảnh báo Nghị định 155/2020/NĐ-CP.
- **Trạng thái Tải / Trống / Lỗi & Phản hồi:** Khối biểu đồ dùng `.widget-placeholder` với 3 thanh `Skeleton` (`12px` cao, nền `--secondary`, độ rộng `100% / 83% / 68%`); khối bảng/trang dùng `.data-state` (cao tối thiểu `140px`, căn giữa) kèm `ef-loader` khi tải, biểu tượng `WarningCircle` màu `--negative` + mã yêu cầu `requestId` + nút `Thử lại` khi lỗi, hoặc biểu tượng `Info` khi rỗng. Phản hồi thao tác `.feedback` bo `6px` đệm `9px 11px` (`error` dùng `--high-soft`/`--negative`, `success` dùng `--low-soft`/`--positive`).

### Inputs / Fields

- **Text Input & Textarea (`[data-slot="input"]`, `textarea`):** Nền `--canvas`, cao tối thiểu `37px`, bo góc `7px`, viền `1px solid var(--line)`, đệm `7px 10px`, chữ `12px`, placeholder màu `--faint` (`opacity: 1`). Khi `:focus-visible`, đổi viền sang `--accent` và bật `outline: 2px solid var(--accent); outline-offset: 1px` (không dùng ring đổ bóng).
- **SelectField & YearControl:** Danh sách chọn gốc ẩn mũi tên hệ điều hành (`appearance: none`), cao `36px`, bo góc `8px`, nền `--surface`, đệm phải `28px` cho biểu tượng `CaretDown` (`13px`). `.year-control` nhóm biểu tượng lịch, nhãn `Năm tài chính` và `<select>` phông `IBM Plex Mono` trong một khung cao `38px` đổi viền `--accent` khi `:focus-within`.
- **Search & Filter Inputs:** Ô tìm kiếm `.search-input` chừa đệm trái `35px` cho kính lúp; ô lọc có đơn vị `.filter-value-with-unit` neo ký hiệu đơn vị (`%`, `x`...) bên phải. Trạng thái không hợp lệ dùng viền cảnh báo (`aria-invalid="true"`) kèm văn bản giải thích rõ ràng bằng tiếng Việt.

### Navigation

- **Sidebar Navigation:** Nhóm rõ theo 4 miền nghiệp vụ từ `PRODUCT.md` (*Kiệt quệ tài chính (VN)*, *Dự báo phá sản (US)*, *Theo dõi & Báo cáo*, *Hệ thống* cho `admin`). Nhãn nhóm `.nav-label` cỡ `10px` (`600`, `--faint`); liên kết `.nav-link` cao tối thiểu `38px`, bo `6px`, cỡ `12px`, khoảng cách icon–nhãn `10px`. Mục hiện tại (`aria-current="page"`) dùng nền `--accent-soft`, chữ `--accent` đậm `700`, icon `weight="bold"` và vạch dẫn bên trái `inset 2px 0 var(--accent)`. Khi thu gọn thành dải icon, mỗi nút hiển thị `Tooltip` phía bên phải. Chân thanh bên đặt trạng thái kết nối (chỉ hiện khi gián đoạn) và nút tài khoản/đăng xuất.
- **Topbar & Command Search:** Thanh trên cùng gồm nút đóng/mở thanh bên, `Breadcrumb` phân cấp (`Không gian làm việc › Trang hiện tại`), nút `.top-search` cao `34px` gắn nhãn phím `Ctrl K` mở `SearchDialog` (`max-width: 440px`, debounce `220ms`, hỗ trợ nhấn `Enter` mở mã đầu tiên) và nút chuyển giao diện Sáng/Tối.
- **Research Tabs & Pagination:** Trang hồ sơ doanh nghiệp dùng thanh tab gạch chân `.research-tabs` (cao tối thiểu `44px`, viền đáy `2px solid var(--accent)` cho tab đang chọn). Phân trang `.pagination` hiển thị phạm vi bản ghi (`1–12 / 693 kết quả`) và số trang bằng `IBM Plex Mono`.

### Data Tables

Bảng dữ liệu là thành phần cốt lõi của không gian Operate mode (`.table-panel` bọc `DataTable` / `.desk-table` trong `frontend/src/components/common.tsx` và `frontend/src/components/ui/table.tsx`):

- **Cấu trúc & Mật độ:** `.table-panel` bỏ đệm ngoài (`padding: 0`) để đường kẻ đầu bảng và chân bảng chạm trọn biên thẻ; phần đầu giữ đệm `16px 19px 14px`, lề trái/phải cột đầu và cột cuối `19px` (`14px` dưới `620px`). Hàng tiêu đề (`thead`) cao `33px`, nền `--secondary`, viền trên/dưới `1px solid var(--line)`, chữ `11px` (`600`, `--faint`). Hàng dữ liệu (`tbody tr`) cao `49px`, chữ `12px` (`--muted`), giá trị nhấn mạnh `strong` màu `--text`.
- **Kỷ luật căn lề & Tương tác dòng:** Cột chữ và mã doanh nghiệp (`CompanyLink` gồm `TickerMark` + mã mono + tên phụ) căn trái; mọi cột số (`.numeric`) căn phải bằng `IBM Plex Mono` + `tabular-nums`. Khi hover hoặc `:focus-within`, hàng chuyển nền `--hover` đồng thời xuất hiện vạch dọc bên trái `box-shadow: inset 2px 0 var(--accent)` trên ô đầu tiên giúp bám dòng chính xác khi quét bảng rộng.
- **Khả năng tiếp cận & Cuộn ngang:** Vùng bọc `.table-region` luôn có `role="region"`, `aria-label`, `<caption className="sr-only">` và `tabIndex={0}` để cuộn ngang bằng phím mũi tên; thanh cuộn mỏng (`scrollbar-width: thin`). Bảng so sánh tự động ghim cột chỉ tiêu bên trái ở màn hình `<= 500px`.

### Recharts & Data Visualizations

Toàn bộ biểu đồ phân tích HOSE/HNX (`frontend/src/components/charts.tsx`, `frontend/src/components/analytics-charts.tsx`) chuẩn hóa trên Recharts 3 + `ChartContainer` (`frontend/src/components/ui/chart.tsx`):

- **Quy ước khung & Trục (Chart Grammar):**
  - **Tắt hoạt ảnh tuyệt đối:** Mọi `<Area>`, `<Line>`, `<Bar>`, `<Scatter>` bắt buộc đặt `isAnimationActive={false}` để phản hồi tức thì khi đổi năm, sàn hoặc lọc khoảng điểm.
  - **Lưới & Trục tối giản:** Chỉ vẽ lưới ngang `<CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />` (ngoại trừ `ScoreScatter` dùng cả lưới dọc/ngang). Ẩn toàn bộ `axisLine` và `tickLine`; nhãn trục dùng `IBM Plex Mono` `10px–11px` màu `--faint`, định dạng `vi-VN`.
  - **Đường dẫn & Điểm nhấn tương tác:** Dùng vạch gióng nét đứt `4 3` hoặc `4 4` (`.chart-year-guide` màu `--chart-line` trên biểu đồ lịch sử, `--chart-guide` trên biểu đồ phân tích). Riêng `HistoryChart` vẽ điểm tròn cố định ở năm mới nhất (`r={4.4}`, viền `2px --surface`) và cụm `HistoryActiveDot` khi tương tác gồm đường gióng ngang về trục Y, vòng quầng `r={9}` (`25% --chart-line`) và tâm `r={5}`.
  - **Con trỏ thông minh & Bàn phím:** Mọi biểu đồ chuỗi thời gian gắn `accessibilityLayer`, mô tả hướng dẫn dùng phím mũi tên trái/phải và hook `useChartPointer` tự chuyển giữa `trigger="hover"` (chuột) và `trigger="click"` (chạm cảm ứng) kèm `touch-action: pan-y pinch-zoom`.
  - **Tooltip chuẩn:** Dùng `.chart-tooltip` (tối thiểu `137px`, `.history-tooltip` `156–230px`), nền `--surface`, viền `1px solid var(--line-strong)`, bo `8px`, `role="status"`, tiêu đề năm/mã ở trên và các hàng nhãn + giá trị `IBM Plex Mono` căn phải.
- **Danh mục biểu đồ hiện có:**
  - `HistoryChart` (`charts.tsx`, cao `206px` trên Tổng quan / `180px` trên trang chi tiết): Biểu đồ miền (`AreaChart`, `type="linear"`, nét `2.4px`, dải tô đơn sắc nhạt `17% → 2.5%` của `--chart-line`) kèm đường ngưỡng tham chiếu `--risk-medium` nét đứt `5 4` nếu có.
  - `MarketTrend` (`analytics-charts.tsx`, cao `245px`): Đường tuyến tính so sánh tỷ lệ rủi ro cao (`--chart-line`, `2.6px`) và tùy chọn đối chiếu Altman Z″ (`--chart-blue`, `2.3px`) có đường dọc đánh dấu năm đang chọn.
  - `RiskHistogram` (`analytics-charts.tsx`, cao `235px`): Biểu đồ cột phân bố theo khoảng `0,1` điểm (`radius={[4, 4, 0, 0]}`, `maxBarSize={38}`), nhấp trực tiếp cột để lọc bảng bên dưới (cột chọn `opacity: 0.86`, cột còn lại `0.35`).
  - `ScoreScatter` (`analytics-charts.tsx`, cao `235px`): Biểu đồ phân tán đối chiếu Altman Z″ (trục X biến đổi `Math.asinh` để xử lý giá trị ngoại lai mà vẫn hiện nhãn gốc `vi-VN`) với điểm dự báo `0–1`, phân màu `HOSE` (`--chart-line`) / `HNX` (`--chart-blue`), kèm hai đường ngưỡng `--risk-high` và `--risk-low`; nhấp điểm mở thẳng hồ sơ doanh nghiệp.
  - `CompanyZTrend`, `FinancialBars`, `ContributionWaterfall` (`analytics-charts.tsx`): Xu hướng Altman Z″ có 3 vùng màu nền mờ (`0.08–0.09` của `--risk-high`/`--risk-medium`/`--risk-low`); cột nhóm/chồng (`stackOffset="sign"`) báo cáo tài chính đơn vị tỷ đồng; biểu đồ thác nước đóng góp tỷ số vào Altman Z″.
  - `ExchangeHeatmap` (`analytics.tsx`): Bảng ma trận nhiệt tương tác theo sàn và năm, mỗi ô cao tối thiểu `45px` bo `7px` hiển thị tỷ lệ % và phân số `rủi ro cao / đã chấm điểm`.
- **Phân hệ nghiên cứu Phá sản doanh nghiệp US (`bankruptcy-charts.tsx`, `bankruptcy.css`):**
  - `BankruptcyScore`: Thanh thước đo ngang `12px` thang `0–1` hiển thị vùng cảnh báo phía trên ngưỡng, vạch ngưỡng dọc và điểm đánh dấu tròn có viền `--surface`, đi kèm dòng cảnh báo điểm chưa hiệu chuẩn xác suất.
  - `BankruptcyFactors`: Biểu đồ cột ngang SHAP (`layout="vertical"`, `maxBarSize={16}`, mặc định 8 yếu tố mạnh nhất có nút mở đủ 18 yếu tố) dùng cặp màu `--bk-increase` / `--bk-decrease`, kèm khối `<details>` mở rộng biểu đồ waterfall điểm nền → đầu ra cuối và bảng số liệu đầy đủ.
  - *Ghi nhận hiện trạng cần lưu ý:* `bankruptcy-charts.tsx` hiện bọc trực tiếp `ResponsiveContainer` của Recharts thay vì `ChartContainer` và đặt font trục mặc định thay vì `IBM Plex Mono` đồng bộ; ghi nhận trung thực để thống nhất khi nâng cấp màn hình nghiên cứu về sau.

## Do's and Don'ts

Các nguyên tắc kiểm soát chất lượng thị giác rút trực tiếp từ mã nguồn và định hướng Operate mode của RiskDesk.

### Do:
- **Do** giữ mọi giá trị KPI, tỷ lệ phần trăm, điểm dự báo, chênh lệch `đpt`, tiền VND/tỷ đồng, cột số bảng và nhãn trục biểu đồ ở `IBM Plex Mono` với `font-variant-numeric: tabular-nums` và định dạng `vi-VN`.
- **Do** sử dụng đúng bộ token ngữ nghĩa CSS (`--shell`, `--canvas`, `--surface`, `--secondary`, `--line`, `--text`, `--muted`, `--accent`, `--risk-*`) để cả chế độ Sáng và Tối tự động đạt chuẩn tương phản.
- **Do** đặt `isAnimationActive={false}`, tắt `axisLine`/`tickLine`, bật `accessibilityLayer` và nối `useChartPointer` trên mọi biểu đồ Recharts mới bọc trong `ChartContainer`.
- **Do** luôn ghép màu sắc trạng thái với dấu hiệu không phụ thuộc màu (chấm tròn + chữ nhãn trong `RiskBadge`, mũi tên + dấu `+`/`−` trong `Delta`, đường nét đứt kèm chú thích ngưỡng) và cung cấp bảng hoặc phần mở rộng `<details>` đối chiếu số liệu thật.
- **Do** duy trì nền phẳng với viền `1px solid var(--line)` ở trạng thái nghỉ và dùng Container Queries trên `#workspace-main` để bố cục tự thích ứng khi thu gọn thanh bên (`Ctrl+B`).
- **Do** giữ ranh giới thị giác và thông điệp rõ ràng giữa phân hệ HOSE/HNX (Xanh thông / Hổ phách / Đỏ thẫm) với màn hình nghiên cứu Phá sản doanh nghiệp US (Xanh cổ vịt `#0c756e` / Đất nung cháy `#9f4d24`), luôn giữ nguyên ngưỡng và cảnh báo giới hạn mô hình.

### Don't:
- **Don't** thêm gradient trang trí màu mè, phát sáng neon, đổ bóng nặng ở trạng thái nghỉ hay `backdrop-filter: blur` lên thẻ, thanh điều hướng hoặc lớp phủ hộp thoại.
- **Don't** bật hoạt ảnh vẽ biểu đồ Recharts hay thêm hiệu ứng chuyển cảnh trình diễn vượt quá `180ms` làm gián đoạn thao tác sàng lọc dữ liệu của chuyên viên.
- **Don't** căn trái cột số trong bảng, bỏ `tabular-nums`, dùng cỡ chữ `clamp()` cho tiêu đề/nhãn trong workspace, hay dùng dấu phẩy hàng nghìn / dấu chấm thập phân kiểu tiếng Anh.
- **Don't** hardcode mã màu trần trong component React hoặc cấu hình Recharts khiến chế độ tối bị gãy tương phản, và không trộn cặp màu nghiên cứu Phá sản US vào các màn hình HOSE/HNX.
- **Don't** sao chép các ngoại lệ cũ từ `bankruptcy.css` / `bankruptcy-charts.tsx` (`radial-gradient` nền chào mừng, bóng nghỉ `.bk-card`, `ResponsiveContainer` rời ngoài `ChartContainer`) sang bất kỳ màn hình mới nào.
- **Don't** vẽ biểu đồ, thẻ KPI hay chuỗi mẫu bằng dữ liệu giả hoặc che giấu trạng thái thiếu dữ liệu (`—`, `Thiếu dữ liệu`) nhằm làm giao diện trông "đầy đặn" hơn.
