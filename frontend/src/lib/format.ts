const integer = new Intl.NumberFormat('vi-VN')
const decimal = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const scoreDecimal = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 3, maximumFractionDigits: 3 })
const ratio = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 4 })
const compactAmount = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 })
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' })

export function count(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  const rounded = Math.round(value)
  if (rounded === 0) return integer.format(0)
  return (rounded < 0 ? '−' : '') + integer.format(Math.abs(rounded))
}

export function percent(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  const rounded = Math.round(value * 10) / 10
  if (rounded === 0) return decimal.format(0) + '%'
  return (rounded < 0 ? '−' : '') + decimal.format(Math.abs(rounded)) + '%'
}

export function score(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  const safe = value === 0 ? 0 : value
  if (safe < 0) {
    const abs = Math.abs(safe)
    if (abs < 0.0005) return '−<0,001'
    return '−' + scoreDecimal.format(abs)
  }
  if (safe > 0 && safe < 0.0005) return '<0,001'
  if (safe >= 0.9995 && safe < 1) return '>0,999'
  return scoreDecimal.format(safe)
}

export function deltaScore(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  if (value === 0) return scoreDecimal.format(0)
  const abs = Math.abs(value)
  if (abs < 0.0005) return (value > 0 ? '+<0,001' : '−<0,001')
  return (value > 0 ? '+' : '−') + scoreDecimal.format(abs)
}

export function number(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  const rounded = Math.round(value * 1e4) / 1e4
  if (rounded === 0) return ratio.format(0)
  return (rounded < 0 ? '−' : '') + ratio.format(Math.abs(rounded))
}

export function billions(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  const rounded = Math.round((value / 1e9) * 100) / 100
  if (rounded === 0) return compactAmount.format(0)
  return (rounded < 0 ? '−' : '') + compactAmount.format(Math.abs(rounded))
}

export function date(value: string | null | undefined) {
  if (!value) return '—'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime()) ? '—' : dateTime.format(parsed)
}

export function signed(value: number | null | undefined, render: (value: number) => string = number) {
  if (value == null || !Number.isFinite(value)) return '—'
  const formatted = render(Math.abs(value))
  if (/^0(?:[.,]0+)?$/.test(formatted)) return formatted
  return (value > 0 ? '+' : value < 0 ? '−' : '') + formatted
}

export function points(value: number | null | undefined) {
  if (value == null || !Number.isFinite(value)) return '—'
  const rounded = Math.round(value * 10) / 10
  if (rounded === 0) return decimal.format(0) + ' đpt'
  return (rounded > 0 ? '+' : '−') + decimal.format(Math.abs(rounded)) + ' đpt'
}

export function formatRatioWithUnit(value: number | null | undefined, unit: string): string {
  if (value == null || !Number.isFinite(value)) return '—'
  return unit === '%' ? percent(value * 100) : number(value) + (unit ? ' ' + unit : '')
}

export function formatSignedRatioDelta(value: number | null | undefined, unit: string): string {
  if (value == null || !Number.isFinite(value)) return '—'
  if (unit === '%') return signed(value * 100, item => decimal.format(item)) + ' đpt'
  return signed(value, number) + (unit ? ' ' + unit : '')
}

export function formatDistanceToThreshold(value: number, threshold: number): string {
  if (!Number.isFinite(value) || !Number.isFinite(threshold)) return '—'
  const diff = value - threshold
  if (Math.abs(diff) < 1e-12) return 'Đúng bằng ngưỡng cảnh báo'
  const abs = Math.abs(diff)
  return (diff > 0 ? 'Vượt ngưỡng ' : 'Thấp hơn ngưỡng ') + score(abs) + ' điểm'
}

export const labels: Record<string, string> = {
  debt_to_assets: 'Nợ / Tổng tài sản', equity_to_assets: 'Vốn chủ sở hữu / Tổng tài sản',
  current_ratio: 'Hệ số thanh toán hiện hành', quick_ratio: 'Hệ số thanh toán nhanh',
  cash_to_assets: 'Tiền / Tổng tài sản', revenue_to_assets: 'Doanh thu / Tổng tài sản',
  net_margin: 'Biên lợi nhuận ròng', roa: 'Sinh lời trên tài sản (ROA)', ebit_to_assets: 'Lợi nhuận trước lãi vay và thuế / Tổng tài sản',
  interest_to_assets: 'Chi phí lãi vay / Tổng tài sản', cfo_to_liabilities: 'Dòng tiền kinh doanh / Nợ',
  cfo_to_assets: 'Dòng tiền kinh doanh / Tổng tài sản', score: 'Điểm dự báo',
  small: 'Nhỏ', medium: 'Trung bình', large: 'Lớn',
  info: 'Thông tin', warning: 'Cảnh báo', critical: 'Nghiêm trọng',
  new: 'Mới', under_review: 'Đang xem xét', resolved: 'Đã xử lý', monitoring: 'Đang theo dõi',
  company: 'Hồ sơ doanh nghiệp', watchlist: 'Danh sách theo dõi', screening: 'Kết quả sàng lọc', bankruptcy: 'Phá sản US',
  admin: 'Quản trị viên', analyst: 'Thành viên', viewer: 'Thành viên',
  queued:'Đang chờ',pending:'Đang chờ',running:'Đang thực hiện',success:'Hoàn tất',succeeded:'Hoàn tất',failed:'Không hoàn tất',
  active:'Đang hoạt động',inactive:'Đã tạm dừng',completed:'Hoàn tất',cancelled:'Đã hủy',unknown:'Chưa xác định',
  precision:'Độ chính xác cảnh báo',recall:'Tỷ lệ nhận diện trường hợp rủi ro',f1:'Điểm cân bằng nhận diện',
  accuracy:'Tỷ lệ dự báo đúng',specificity:'Tỷ lệ nhận diện trường hợp không rủi ro',
  auc:'Khả năng phân biệt (AUC)',roc_auc:'Khả năng phân biệt (ROC-AUC)',pr_auc:'Chất lượng nhận diện nhóm rủi ro (PR-AUC)',
  altman_z_score:'Điểm Altman Z', forecast_year:'Năm dự báo', fiscal_year:'Năm tài chính',
  total_assets:'Tổng tài sản',current_assets:'Tài sản ngắn hạn',liabilities:'Nợ phải trả',equity:'Vốn chủ sở hữu',
  net_income:'Lợi nhuận sau thuế',revenue:'Doanh thu thuần',interest_expense:'Chi phí lãi vay',
  ebit:'Lợi nhuận trước lãi vay và thuế',cfo:'Dòng tiền kinh doanh',

}

export function metricLabel(key: string): string {
  if (key.startsWith('missingindicator_')) return 'Thiếu dữ liệu: ' + metricLabel(key.slice('missingindicator_'.length))
  if (key.endsWith('_lag1')) return metricLabel(key.slice(0, -5)) + ' (năm trước)'
  return labels[key] ?? (/[À-ỹĐđ]/.test(key) && !key.includes('_') ? key : 'Chỉ tiêu chưa có tên')
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
