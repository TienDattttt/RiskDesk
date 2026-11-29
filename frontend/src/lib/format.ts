const integer = new Intl.NumberFormat('vi-VN')
const decimal = new Intl.NumberFormat('vi-VN', { minimumFractionDigits: 1, maximumFractionDigits: 1 })
const ratio = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 4 })
const compactAmount = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 })
const dateTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' })

export const count = (value: number) => integer.format(value)
export const percent = (value: number | null | undefined) => value == null ? '—' : decimal.format(value) + '%'
export function score(value: number | null | undefined) {
  if (value == null) return '—'
  if (value > 0 && value < 0.0005) return '<0,1%'
  if (value >= 0.9995 && value < 1) return '>99,9%'
  return percent(value * 100)
}
export const number = (value: number | null | undefined) => value == null ? '—' : ratio.format(value)
export const billions = (value: number | null | undefined) => value == null ? '—' : compactAmount.format(value / 1e9)
export const date = (value: string | null | undefined) => value ? dateTime.format(new Date(value)) : '—'
export const signed = (value: number, render: (value: number) => string = number) => (value > 0 ? '+' : value < 0 ? '−' : '') + render(Math.abs(value))
export const points = (value: number) => signed(value, item => decimal.format(item)) + ' đpt'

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
  company: 'Hồ sơ doanh nghiệp', watchlist: 'Danh sách theo dõi', screening: 'Kết quả sàng lọc',
  admin: 'Quản trị viên', analyst: 'Chuyên viên', viewer: 'Người xem',
}

export function metricLabel(key: string): string {
  if (key.endsWith('_lag1')) return metricLabel(key.slice(0, -5)) + ' (năm trước)'
  return labels[key] ?? key
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
