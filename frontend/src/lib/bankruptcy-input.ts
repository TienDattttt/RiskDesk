import type { Schema } from './api.ts'
import { parseStrictViNumber } from './number-input.ts'

export type BankruptcyFeature = Schema<'FeatureInfo'>
export type BankruptcyInfo = Schema<'BankruptcyInfo'>
export type BankruptcyResult = Schema<'BankruptcyResult'>
export type BankruptcyBatchResponse = Schema<'BankruptcyBatchResponse'>
export type BankruptcyAssessmentSummary = Schema<'BankruptcyAssessmentSummary'>
export type BankruptcyAssessmentDetail = Schema<'BankruptcyAssessmentDetail'>
export type BankruptcyAssessmentPage = Schema<'BankruptcyAssessmentPage'>
export type AltmanUSResult = Schema<'AltmanUSResult'>

export const BANKRUPTCY_FEATURE_KEYS = Array.from({ length: 18 }, (_, index) => `X${index + 1}`)
export const NONNEGATIVE_BANKRUPTCY_FEATURES = new Set(['X2', 'X3', 'X5', 'X8', 'X10', 'X11', 'X14', 'X17'])
export const MAX_BANKRUPTCY_BATCH_ROWS = 200

export const bankruptcyFeatureNames: Record<string,string> = {
  "X1": "Tài sản ngắn hạn",
  "X2": "Giá vốn hàng bán",
  "X3": "Khấu hao",
  "X4": "EBITDA",
  "X5": "Hàng tồn kho",
  "X6": "Lợi nhuận ròng",
  "X7": "Các khoản phải thu",
  "X8": "Vốn hóa thị trường",
  "X9": "Doanh thu thuần",
  "X10": "Tổng tài sản",
  "X11": "Nợ dài hạn",
  "X12": "EBIT",
  "X13": "Lợi nhuận gộp",
  "X14": "Nợ ngắn hạn",
  "X15": "Lợi nhuận giữ lại",
  "X16": "Tổng doanh thu",
  "X17": "Tổng nợ phải trả",
  "X18": "Chi phí hoạt động"
}

export function bankruptcyFeatureLabel(label: string): string {
  label = bankruptcyFeatureNames[label] ?? label
  if(label === 'EBITDA') return 'Lợi nhuận trước lãi vay, thuế và khấu hao (EBITDA)'
  if(label === 'EBIT') return 'Lợi nhuận trước lãi vay và thuế (EBIT)'
  return label
}

const modelLimitLabels:Record<string,string>={
  'Inferred event years; not independently verified legal events':'Năm xảy ra sự kiện được suy ra từ dữ liệu, chưa được đối chiếu độc lập với hồ sơ pháp lý.',
  'No publication timestamps; not a point-in-time or 12-month backtest':'Dữ liệu không có thời điểm công bố, nên kiểm định chưa mô phỏng thông tin có sẵn tại từng thời điểm và không phải kiểm định dự báo trước 12 tháng.',
  'Currency scale not independently verified':'Đơn vị và thang tiền tệ chưa được xác minh độc lập.',
  'Not validated for Vietnam':'Mô hình chưa được kiểm định cho doanh nghiệp Việt Nam.',
}
export function bankruptcyLimitLabel(message:string){return modelLimitLabels[message]??message}

export function parseBankruptcyAmount(text: string): number | null {
  const parsed = parseStrictViNumber(text, { allowAccountingParens: false, maxAbs: 1e18 })
  return parsed === null || Number.isNaN(parsed) ? null : parsed
}

export function isValidBankruptcyYear(reportYear: number, currentYear = new Date().getFullYear()): boolean {
  return Number.isInteger(reportYear) && reportYear >= 1999 && reportYear <= currentYear
}

export function validateBankruptcyFeatures(
  features: Partial<Record<string, number | null>>,
  reportYear: number | null,
  currentYear = new Date().getFullYear(),
): Record<string, string> {
  const errors: Record<string, string> = {}
  if (reportYear === null || !isValidBankruptcyYear(reportYear, currentYear)) {
    errors.year = `Năm báo cáo phải từ 1999 đến ${currentYear}.`
  }
  for (const key of BANKRUPTCY_FEATURE_KEYS) {
    const value = features[key]
    if (value == null || !Number.isFinite(value)) {
      errors[key] = 'Nhập số hợp lệ, ví dụ 1.234,56; không để trống.'
      continue
    }
    if (NONNEGATIVE_BANKRUPTCY_FEATURES.has(key) && value < 0) {
      errors[key] = `${bankruptcyFeatureLabel(key)} không được âm.`
    }
  }
  const x1 = features.X1
  const x5 = features.X5
  const x10 = features.X10
  const x14 = features.X14
  const x17 = features.X17
  if (!errors.X10 && x10 != null && x10 <= 0) {
    errors.X10 = 'Tổng tài sản phải lớn hơn 0.'
  }
  if (!errors.X1 && !errors.X10 && x1 != null && x10 != null && x1 > x10) {
    errors.X1 = 'Tài sản ngắn hạn không được lớn hơn tổng tài sản.'
  }
  if (!errors.X14 && !errors.X17 && x14 != null && x17 != null && x14 > x17) {
    errors.X14 = 'Nợ ngắn hạn không được lớn hơn tổng nợ phải trả.'
  }
  if (!errors.X5 && !errors.X1 && x5 != null && x1 != null && x5 > x1) {
    errors.X5 = 'Hàng tồn kho không được lớn hơn tài sản ngắn hạn.'
  }
  return errors
}

export type ParsedBankruptcyCsvRow = {
  rowId: string
  lineNumber: number
  displayName: string
  reportYear: number | null
  features: Record<string, number>
  rawInvalidKeys: string[]
  error: string | null
}

function splitCsvLine(line: string, separator: string): string[] {
  const pattern = separator === ';' ? /"((?:[^"]|"")*)"|([^";]*)/y : /"((?:[^"]|"")*)"|([^",]*)/y
  const cells: string[] = []
  for (let start = 0; start <= line.length;) {
    pattern.lastIndex = start
    const match = pattern.exec(line)
    if (!match || (pattern.lastIndex < line.length && line[pattern.lastIndex] !== separator)) {
      throw new Error('Tệp CSV có ô dữ liệu sai định dạng.')
    }
    cells.push((match[1]?.replaceAll('""', '"') ?? match[2]).trim())
    start = pattern.lastIndex + 1
  }
  return cells
}

function escapeCsvCell(raw: string, separator = ';'): string {
  const text = /^[=+\-@\t\r]/.test(raw) ? "'" + raw : raw
  if (text.includes(separator) || text.includes('"') || text.includes('\n') || text.includes('\r')) {
    return '"' + text.replaceAll('"', '""') + '"'
  }
  return text
}

function formatViDecimal(value: number): string {
  if (!Number.isFinite(value)) return '0'
  if (value === 0) return '0'
  const sign = value < 0 ? '-' : ''
  const raw = String(Math.abs(value))
  if (!/[eE]/.test(raw)) return sign + raw.replace('.', ',')
  const [mantissa, expText] = raw.toLowerCase().split('e')
  const exp = Number(expText)
  const [whole, frac = ''] = mantissa.split('.')
  const digits = whole + frac
  const decimalPos = whole.length + exp
  if (decimalPos <= 0) {
    return sign + '0,' + '0'.repeat(-decimalPos) + digits
  }
  if (decimalPos >= digits.length) {
    return sign + digits + '0'.repeat(decimalPos - digits.length)
  }
  return sign + digits.slice(0, decimalPos) + ',' + digits.slice(decimalPos)
}

export function bankruptcyCsvTemplate(examples: Schema<'BankruptcyExample'>[] = []): string {
  const headers = ['display_name', 'report_year', ...BANKRUPTCY_FEATURE_KEYS]
  const sample = examples[0]
  const rows = [headers.join(';')]
  if (sample) {
    rows.push([
      escapeCsvCell(sample.name, ';'),
      String(sample.report_year),
      ...BANKRUPTCY_FEATURE_KEYS.map(key => formatViDecimal(sample.features[key] ?? 0)),
    ].join(';'))
  }
  return '\uFEFF' + 'sep=;\r\n' + rows.join('\r\n') + '\r\n'
}

export function parseBankruptcyCsv(source: string): { rows: ParsedBankruptcyCsvRow[]; headerError: string | null } {
  const lines = source.replace(/^\uFEFF/, '').split(/\r\n|\n|\r/).filter(line => line.trim())
  const directive = /^sep=([,;])$/i.exec(lines[0]?.trim() ?? '')
  if (directive) lines.shift()
  if (lines.length < 2) {
    return { rows: [], headerError: 'Tệp CSV cần có dòng tiêu đề và ít nhất 1 hồ sơ.' }
  }
  const headerLine = lines[0]
  const dataLines = lines.slice(1)
  if (dataLines.length > MAX_BANKRUPTCY_BATCH_ROWS) {
    return { rows: [], headerError: `Mỗi tệp CSV tối đa ${MAX_BANKRUPTCY_BATCH_ROWS} hồ sơ (hiện có ${dataLines.length} dòng).` }
  }
  const separator = directive?.[1] ?? (headerLine.includes(';') ? ';' : ',')
  let headers: string[]
  try {
    headers = splitCsvLine(headerLine, separator)
  } catch (error) {
    return { rows: [], headerError: error instanceof Error ? error.message : 'Tiêu đề CSV không hợp lệ.' }
  }
  const columnMap = new Map<string, number>()
  headers.forEach((rawName, index) => {
    const trimmed = rawName.trim()
    const key = /^x\d+$/i.test(trimmed) ? trimmed.toUpperCase() : trimmed.toLowerCase()
    if (!columnMap.has(key)) columnMap.set(key, index)
  })
  const missingCols = ['report_year', ...BANKRUPTCY_FEATURE_KEYS].filter(col => !columnMap.has(col))
  if (missingCols.length) {
    return { rows: [], headerError: `Thiếu cột bắt buộc trong CSV: ${missingCols.map(key=>key==='report_year'?'Năm báo cáo':bankruptcyFeatureLabel(key)).join(', ')}.` }
  }

  const rows: ParsedBankruptcyCsvRow[] = dataLines.map((line, idx) => {
    const lineNumber = idx + 2
    const rowId = `row-${idx + 1}`
    let cells: string[]
    try {
      cells = splitCsvLine(line, separator)
    } catch (error) {
      return {
        rowId,
        lineNumber,
        displayName: '',
        reportYear: null,
        features: {},
        rawInvalidKeys: [...BANKRUPTCY_FEATURE_KEYS],
        error: error instanceof Error ? error.message : 'Dòng CSV sai định dạng.',
      }
    }
    if (cells.length !== headers.length) {
      return {
        rowId,
        lineNumber,
        displayName: '',
        reportYear: null,
        features: {},
        rawInvalidKeys: [...BANKRUPTCY_FEATURE_KEYS],
        error: `Số cột (${cells.length}) không khớp tiêu đề (${headers.length}).`,
      }
    }
    const displayName = (columnMap.has('display_name') ? cells[columnMap.get('display_name')!] : '').slice(0, 120)
    const rawYear = cells[columnMap.get('report_year')!]
    const reportYear = /^\d{4}$/.test(rawYear) ? Number(rawYear) : null
    const features: Record<string, number> = {}
    const rawInvalidKeys: string[] = []
    for (const key of BANKRUPTCY_FEATURE_KEYS) {
      const parsed = parseBankruptcyAmount(cells[columnMap.get(key)!] ?? '')
      if (parsed === null) rawInvalidKeys.push(key)
      else features[key] = parsed
    }
    const rowErrors = validateBankruptcyFeatures(features, reportYear)
    const firstError = Object.values(rowErrors)[0] ?? null
    return {
      rowId,
      lineNumber,
      displayName,
      reportYear,
      features,
      rawInvalidKeys,
      error: firstError,
    }
  })

  return { rows, headerError: null }
}
