# Audit RiskDesk — lượt đầu ngày 03/12/2026

## Snapshot và kết luận

- Branch: `codex/bankruptcy-prediction`.
- HEAD được review: `1e750e5e3177f55878323717dc1457109f17ca72`.
- Mã ứng dụng/model/data được giữ nguyên; working tree bổ sung bộ hướng dẫn audit, nguồn tham chiếu và báo cáo. Không commit/push.
- Có **một defect xác nhận trên chức năng hiện tại (RD-002, P2)**, **một defect có điều kiện đã tái hiện bằng dữ liệu synthetic (RD-003, P2)** và **một vấn đề Model Risk cần chốt policy (RD-001, chưa gán severity defect)**. Không xác nhận P0/P1 trong phạm vi này; điều này không chứng minh hệ thống không có P0/P1.
- Chưa đủ cơ sở xác nhận nghiệp vụ hoàn chỉnh, an toàn production hoặc model phù hợp dự báo phá sản tại Việt Nam.

## Phương pháp và coverage

Ba reviewer có ngữ cảnh độc lập: (1) BMAD Business Analyst + wshobson security; (2) BMAD architect + wshobson code/performance; (3) finance + Model Risk của RiskDesk. Coordinator kiểm tra lại candidate, chạy probe riêng và hợp nhất kết quả. Đây là ba lượt đọc với nhiều góc nhìn, không phải bảy chuyên gia con người hoặc bảy lượt độc lập.

Đã đọc các luồng auth/admin, companies/peers, screening/portfolio, watchlist, alert, report, model registry/runtime, batch worker/importer, inference hai model, nhãn/huấn luyện phá sản và UI tương ứng. Đối chiếu tài liệu với code; các hạn chế đã công bố không bị tự động tính thành lỗi mới.

Chưa chạy HTTP toàn stack, DB SQL Server/Redis/Celery integration, kiểm thử xâm nhập, dependency/CVE scan, tải đồng thời hoặc kiểm tra trực quan trình duyệt. Không đọc `.env`, không thay dữ liệu vận hành. Các nhận xét hiệu năng chưa được coi là bottleneck đã đo.

## RD-001 — decision / Model Risk concern: điểm vượt ngưỡng dù target kế toán đã bị loại trừ

**Vai trò:** Finance + Model Risk; coordinator tái hiện độc lập.

**Bằng chứng:** `backend/app/modules/inference/statements.py:21`, `:110`, `:112`, `:138`; `frontend/src/components/scoring-result.tsx:29`, `:52`; định nghĩa nhãn `bad_t AND bad_(t+1)` tại `e2e_fin_distress.ipynb:331`, `:417`. Model runtime được kiểm tra trực tiếp công bố target `reported EBIT < normalized interest in two consecutive fiscal years`.

**Actor/trigger:** người dùng nhập BCTC cân đối hai năm, năm t có EBIT đủ bù lãi vay nhưng tỷ số những mặt khác khiến classifier vượt threshold.

**Cơ sở và invariant còn cần chốt:** với mục tiêu `bad_t AND bad_(t+1)`, quan sát `bad_t=False` đã loại trừ conjunction đó. Cần chủ sản phẩm xác định `prediction` chỉ là kết quả so sánh raw classifier score với threshold, hay quyết định cảnh báo nghiệp vụ phải áp thêm điều kiện đã quan sát. Code hiện tại thực hiện ý nghĩa thứ nhất; chưa có contract bắt buộc ý nghĩa thứ hai.

**Actual:** hai API nhập báo cáo/tỷ số chấm classifier không áp gating điều kiện đã biết; `prediction=1` được trả cùng `current_interest_shortfall=False`. UI ghi chính xác **“Điểm đạt ngưỡng cảnh báo”**, **“Điểm mô hình”** và giải thích điều kiện thiếu hụt kéo dài chưa thỏa. Vì vậy không đủ cơ sở khẳng định hai thông tin này tự mâu thuẫn hoặc UI đang khẳng định sự kiện sẽ xảy ra.

**Tái hiện đã chạy:** dùng `load_model(Path('release/runtime/financial_distress_model.joblib'))`, `StatementScoringRequest`, `score_statements` với `entity_type='non_financial'`, `report_scope='standalone'` và hai bộ số sau. Đơn vị chung synthetic, không phải dữ liệu công ty thật.

```python
current = dict(
    year=2025, total_assets=1000, liabilities=276, equity=724,
    current_assets=161.9, current_liabilities=200, inventories=32.6,
    cash=23.6, revenue=129, net_income=41.7, ebit=4.87,
    interest_expense=2.65, cfo=-3.96)
previous = dict(
    year=2024, total_assets=1000, liabilities=265, equity=735,
    current_assets=76.46, current_liabilities=200, inventories=24.44,
    cash=14.5, revenue=235, net_income=81.8, ebit=.378,
    interest_expense=4.404, cfo=14.45)
```

Output thật: `current_interest_shortfall=False`, `score=0.22445587862204527`, `threshold=0.1981257097891893`, `prediction=1`, `forecast_year=2026`.

Coordinator cũng chấm lại `release/runtime/scoring_dataset.csv` bằng artifact hiện tại: trong **7.458 dòng current_bad=0 có 23 cảnh báo**, điểm lớn nhất `0.36612131486768906`. Đây là tính lại offline trên đầu vào đi kèm; không truy vấn hoặc khẳng định trạng thái DB đang chạy.

**Rủi ro/điểm cần quyết định:** raw classifier vẫn vượt ngưỡng trong trường hợp target đã bị loại bởi quan sát hiện tại. Nếu ngưỡng được sử dụng để ưu tiên xem xét/giám sát, đây có thể là cảnh báo không cần thiết. Chưa có bằng chứng người dùng hiểu nhầm thông điệp hiện tại. Luồng batch dùng classifier này; cần đánh giá policy score lưu và alert trước khi sửa.

**Phản biện độc lập và phân loại cuối:** classifier không bị ràng buộc có thể tạo false positive; số học model không bị lỗi và hợp đồng `prediction = score >= threshold` được thực hiện đúng. UI cũng đã tách điểm model với quan sát kế toán. Reviewer cuối yêu cầu hạ candidate từ defect xuống decision/Model Risk concern do thiếu căn cứ bắt buộc gating. Coordinator chấp nhận phản biện; số probe vẫn giữ làm bằng chứng cho quyết định sản phẩm, không làm bằng chứng đủ cho lỗi đã xác nhận.

**Hướng xử lý:** chốt có cần quyết định cảnh báo riêng áp điều kiện kế toán bên cạnh raw model score hay giữ contract hiện tại với diễn giải phù hợp. Không đơn giản ghi đè score rồi giữ nguyên SHAP/metrics. Nếu chọn gating, regression cần bao gồm EBIT > interest, EBIT = interest, bad_t=True, thiếu dữ liệu và cùng hành vi giữa statements, ratios, batch, alert, report.

## RD-002 — P2 / defect / confidence cao: PDF tải ra thiếu phiên bản model

**Vai trò:** Architecture/Model provenance; coordinator kiểm tra độc lập.

**Bằng chứng:** `backend/app/modules/reporting/pdf.py:173`, `:192`, `:209`; `backend/app/modules/reporting/service.py:84`. `backend/README.md:162` công bố footer có model version. Version được lưu trong DB report nhưng không được in vào PDF. Footer hiện chỉ có giờ tạo, disclaimer và số trang.

**Actor/trigger:** người dùng tải/chia sẻ company PDF sau đó model được promote/rollback, hoặc có nhiều bản báo cáo cùng công ty/năm.

**Expected:** file độc lập cho biết model tạo ra dự báo như contract đã công bố. **Actual:** người nhận chỉ có điểm/mức rủi ro, không có model version; threshold cũng không được in.

**Kiểm chứng:** gọi `_build_company_pdf` với marker `AUDIT-VERSION-UNIQUE`, score `.4`, threshold `.25`, history một version, sau `_register_fonts()`. Thay `SimpleDocTemplate`/canvas bằng collector trong bộ nhớ, thu paragraph, table và footer: **18 trường text, version_present=False, threshold_present=False**. Đã kiểm tra code dựng nội dung, không render/đánh giá bố cục một file PDF thật.

**Tác động:** file rời hệ thống mất dấu vết model; metadata SQL không đi cùng file. Không phải lỗi lộ dữ liệu.

**Hướng xử lý:** in model version và threshold của score đang báo cáo, giữ rõ thông tin khi lịch sử có nhiều model; regression kiểm tra text của PDF tải ra chứa version marker và ngưỡng. Bổ sung kiểm tra trực quan sau sửa.

## RD-003 — P2 / conditional defect / confidence cao về code: cohort quy mô lịch sử dùng sàn hiện tại

**Vai trò:** Architecture + Finance; hai reviewer và coordinator đối chiếu.

**Bằng chứng:** `backend/app/modules/portfolio/service.py:71` và `:77` chọn/partition bằng `Company.exchange`; Companies peer tại `backend/app/modules/companies/service.py:294` dùng `fiscal_exchange()` theo báo cáo cùng năm. Comment tại Portfolio nói khớp percentile Companies; README quy định cùng sàn/cùng năm.

**Trigger:** dữ liệu hợp lệ có công ty chuyển sàn qua các năm, xem distribution `group_by=size_bucket` hoặc heatmap fallback trong năm lịch sử.

**Expected:** cohort dùng sàn của năm đang xem. **Actual:** dùng sàn mới nhất trong master Company.

**Probe đã chạy:** chính query `_size_groups(2020)` trên SQLite in-memory, đăng ký `json_value`, adapter `TryCast→CAST` chỉ với giá trị số hợp lệ. Đây không thay thế kiểm thử SQL Server.

| DN synthetic | Sàn hiện tại | Sàn 2020 | Tài sản | Actual | Expected theo sàn 2020 |
|---|---|---|---:|---|---|
| A | HOSE | HNX | 100 | small | large |
| B | HOSE | HOSE | 1000 | large | medium |
| C | HNX | HNX | 10 | small | small |
| D | HNX | HNX | 20 | large | medium |

**Phạm vi tác động:** reviewer tài chính kiểm tra snapshot balance-sheet đi kèm chưa thấy sàn năm khác sàn mới nhất, nên **chưa ghi nhận ảnh hưởng trên dữ liệu đóng gói**. Defect có điều kiện ở khả năng nhập/đọc dữ liệu lịch sử chuyển sàn; không khẳng định dashboard hiện tại đang sai các con số này.

**Hướng xử lý:** population dùng cùng `fiscal_exchange()` với Companies; regression giữa Portfolio/Companies với fixture chuyển sàn và tie/singleton. Không thay score gốc.

## Các quyết định nghiệp vụ cần chốt

### DEC-001 — Batch staging có được ảnh hưởng monitoring chính thức không?

Admin có thể chọn model staging/archived tại `backend/app/modules/admin/router.py:87`. Worker lưu score và sinh alert phiên bản đó (`backend/app/workers/scoring.py:151`, `:158`). Companies/Portfolio/Watchlist dùng score mới nhất, còn Screening dùng model hiện hành (`backend/app/modules/screening/service.py:63`). Vì README đã công bố cả quy tắc latest và batch theo version, chưa tự gán đây là defect.

Nếu batch ngoài production phục vụ thử nghiệm, cần tách dữ liệu/alert thử khỏi monitoring. Nếu là vận hành hợp lệ, phải làm rõ cơ sở model giữa các màn hình. Đây là quyết định cần chủ sản phẩm xác nhận, chưa có câu trả lời mặc định từ reviewer.

### DEC-002 — Có cần lịch sử điểm tại mọi thời điểm không?

`overwrite=True` sửa row cũ và `scored_at` (`backend/app/workers/scoring.py:109`, `:116`). Watchlist `/changes?since=` chỉ dùng bản ghi còn lại trước mốc, trong khi snapshot lần xem gần nhất được lưu riêng. README đã nêu giới hạn này. Nếu cần audit trail điểm đầy đủ, cần version lịch sử hoặc event snapshot; nếu chỉ cần lần xem gần nhất, luồng hiện tại có cơ sở.

### DEC-003 — Màn hình phá sản Mỹ là demo nghiên cứu hay sản phẩm phục vụ doanh nghiệp Việt Nam?

Code/UI có công bố dữ liệu Mỹ, chưa kiểm định VN, đơn vị `dataset_native`, event year suy luận, chưa calibration, không có publication timestamps. Không xác nhận defect chỉ vì có lựa chọn VN. Tuy nhiên nếu mục tiêu sản phẩm là người dùng nhập BCTC Việt Nam để nhận dự báo sử dụng thực tế, phạm vi hiện tại chưa đáp ứng; thêm cảnh báo không thay thế kiểm định hoặc ánh xạ đơn vị.

### DEC-004 — Vòng đời tài khoản vô hiệu hóa

Đã bỏ reset password và đổi trạng thái qua PATCH/form sửa; DELETE vẫn vô hiệu hóa. Cần xác định quy trình khôi phục tài khoản, người được cấp quyền và nhu cầu sản phẩm. Không tự gọi soft delete hoặc admin reset là lỗ hổng chỉ dựa vào tên hành động.

## Những candidate đã bác bỏ hoặc giới hạn đã biết

- Admin list toàn bộ report nhưng download-own: có contract và UI ẩn download report người khác; chưa có bằng chứng truy cập trái phép.
- Viewer không có watchlist được chia sẻ; assigned_to của watchlist không tự cấp quyền xem: hạn chế được công bố, không tự tạo policy chia sẻ.
- Rule đổi mức rủi ro chỉ low→high: UI/docs đã nói rõ, không báo bug do không nhận medium→high.
- Hai model có contract độc lập; ML v2 `.pkl` không phải runtime production tỷ số. Không trộn metrics/nhãn giữa hai model.
- Cache portfolio tối đa 300 giây, khóa batch toàn cục, tải nhiều row vào RAM: có rủi ro khi mở rộng nhưng chưa đo tải, chưa kết luận là điểm nghẽn đang xảy ra.
- US model: inferred events, thiếu ngày công bố, đơn vị chưa xác minh, chưa kiểm định VN và output chưa hiệu chuẩn là hạn chế đã công bố, không được biến thành nhiều bug trùng nhau.

## Kiểm chứng thực hiện trong lượt này

| Kiểm tra | Kết quả hiện tại |
|---|---|
| `npm test` tại frontend | 16 passed, 0 failed, 0 skipped. |
| `npm run build` tại frontend | TypeScript/Vite thành công; có warning chunk >500 kB, chưa có đo hiệu năng trình duyệt. |
| `pytest backend/tests/modules/inference backend/tests/test_health.py backend/tests/test_database_config.py -q` | 25 passed, 10 skipped; các test tích hợp DB trong phạm vi bị skip. |
| `unittest discover -s research/bankruptcy/tests -v` | 7 passed, 2 skipped. Hai test artifact dùng cứng `/workspace/release/bankruptcy`, không thấy artifact ở đường dẫn Linux khi chạy trên Windows. |
| US artifact probe với đường dẫn local thật | 2 ví dụ, mỗi ví dụ 18 contributions, threshold/prediction và SHAP additivity đạt; sửa model trong thư mục tạm bị checksum từ chối. |
| RD-001 | Probe synthetic và chấm lại 7.458 dòng current_bad=0 đều tái hiện. |
| RD-002 | Collector nội dung/footer tái hiện thiếu model version. |
| RD-003 | Query thật trên SQLite in-memory có adapter tái hiện sai cohort; chưa test SQL Server. |

Dùng Python `backend/.venv/Scripts/python.exe` với `PYTHONPATH` trỏ `backend/` cho các lệnh Python trên. Không dùng kết quả test cũ trong `docs/bankruptcy/verification.md` để khẳng định toàn stack hiện tại đạt.

## Thứ tự xử lý đề xuất

1. Chốt contract kết luận cảnh báo RD-001 trước khi thay raw score, threshold hoặc diễn giải SHAP.
2. Bổ sung provenance trong PDF và test file tải ra (RD-002).
3. Sửa cohort lịch sử và bổ sung fixture chuyển sàn (RD-003).
4. Chốt DEC-001/002 để tránh sửa theo một policy sản phẩm chưa được thống nhất.
5. Tiếp tục audit runtime trên SQL Server/Redis/Celery biệt lập, UI và kiểm thử đồng thời; không coi lượt này là chứng nhận toàn dự án.
