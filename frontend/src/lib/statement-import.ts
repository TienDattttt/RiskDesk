export const statementGroups = [
  {
    label: 'Tình hình tài chính',
    fields: [
      { key: 'total_assets', label: 'Tổng tài sản', required: true },
      { key: 'liabilities', label: 'Tổng nợ phải trả', required: true },
      { key: 'equity', label: 'Vốn chủ sở hữu', required: true },
      { key: 'current_assets', label: 'Tài sản ngắn hạn', required: true },
      { key: 'current_liabilities', label: 'Nợ ngắn hạn', required: true },
      { key: 'inventories', label: 'Hàng tồn kho ròng', required: false },
      { key: 'cash', label: 'Tiền và tương đương tiền', required: false },
      { key: 'separate_noncontrolling_interest', label: 'Lợi ích cổ đông không kiểm soát', required: false,
        hint: 'Chỉ điền nếu trình bày ngoài dòng vốn chủ sở hữu.' },
    ],
  },
  {
    label: 'Kết quả kinh doanh',
    fields: [
      { key: 'revenue', label: 'Doanh thu thuần', required: true },
      { key: 'net_income', label: 'Lợi nhuận sau thuế', required: false },
      { key: 'ebit', label: 'EBIT', required: true, hint: 'Lợi nhuận trước lãi vay và thuế trình bày trực tiếp.' },
      { key: 'interest_expense', label: 'Chi phí lãi vay', required: true, hint: 'Nhập số dương hoặc 0.' },
    ],
  },
  {
    label: 'Lưu chuyển tiền tệ',
    fields: [{ key: 'cfo', label: 'Lưu chuyển tiền thuần từ hoạt động kinh doanh', required: false }],
  },
] as const

export const statementFields = statementGroups.flatMap(group => [...group.fields])

export function parseFiscalYear(value: string) {
  const year = Number(value)
  return /^\d{4}$/.test(value) && year >= 2001 && year <= new Date().getFullYear() ? year : null
}

export function parseStatementAmount(raw: string): number | null {
  const text = raw.trim()
  if (!text) return null
  const amount = /^\([^()]+\)$/.test(text) ? '-' + text.slice(1, -1).trim() : text
  if (/^[+-]?[1-9]\d{0,2}(?:\.\d{3})+(?:,\d+)?$/.test(amount)) {
    return Number(amount.replaceAll('.', '').replace(',', '.'))
  }
  if (!/^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$/.test(amount)) return NaN
  return Number(amount.replace(',', '.'))
}

export function parseRatioImport(source: string, expected: string[], companyModel: boolean) {
  const data = JSON.parse(source)
  const ratios = data?.features ?? data
  if (!ratios || typeof ratios !== 'object' || Array.isArray(ratios)
    || Object.keys(ratios).length !== expected.length
    || expected.some(key => !Number.isFinite(ratios[key]))) {
    throw new Error('Tệp JSON cần có đủ các tỷ số hữu hạn của mô hình.')
  }
  let year: number | undefined
  let entityType: 'financial' | 'non_financial' | undefined
  if (companyModel && ratios !== data) {
    if (Object.hasOwn(data, 'year')) {
      if (typeof data.year !== 'number' || !parseFiscalYear(String(data.year))) {
        throw new Error('Năm tài chính trong tệp JSON chưa hợp lệ.')
      }
      year = data.year
    }
    if (Object.hasOwn(data, 'entity_type')) {
      if (data.entity_type !== 'non_financial' && data.entity_type !== 'financial') {
        throw new Error('Loại doanh nghiệp trong tệp JSON chưa hợp lệ.')
      }
      entityType = data.entity_type
    }
  }
  return { year, entityType, ratios: ratios as Record<string, number> }
}

export function statementTemplate(year: number) {
  return '\uFEFF' + ['sep=;', 'Chỉ tiêu;' + year + ';' + (year - 1),
    ...statementFields.map(field => field.label + ';;')].join('\r\n') + '\r\n'
}

function csvRow(line: string, separator: string) {
  const fieldPattern = separator === ';' ? /"((?:[^"]|"")*)"|([^";]*)/y : /"((?:[^"]|"")*)"|([^",]*)/y
  const cells: string[] = []
  for (let start = 0; start <= line.length;) {
    fieldPattern.lastIndex = start
    const match = fieldPattern.exec(line)
    if (!match || (fieldPattern.lastIndex < line.length && line[fieldPattern.lastIndex] !== separator)) {
      throw new Error('Tệp CSV có ô dữ liệu sai định dạng.')
    }
    cells.push((match[1]?.replaceAll('""', '"') ?? match[2]).trim())
    start = fieldPattern.lastIndex + 1
  }
  if (cells.length !== 3) throw new Error('Mỗi dòng CSV cần một chỉ tiêu và hai giá trị theo năm.')
  return cells
}

export function parseStatementCsv(source: string) {
  const lines = source.replace(/^\uFEFF/, '').split(/\r\n|\n|\r/).filter(line => line.trim())
  const directive = /^sep=([,;])$/i.exec(lines[0]?.trim() ?? '')
  if (directive) lines.shift()
  const [header, ...rows] = lines
  if (!header || !rows.length) throw new Error('Tệp CSV cần có tiêu đề và ít nhất một dòng chỉ tiêu.')
  const separator = directive?.[1] ?? (header.includes(';') ? ';' : ',')
  const [label, firstYear, secondYear] = csvRow(header, separator)
  const year = parseFiscalYear(String(Math.max(Number(firstYear), Number(secondYear))))
  if (label !== 'Chỉ tiêu' || !year || !/^\d{4}$/.test(firstYear) || !/^\d{4}$/.test(secondYear)
      || Math.abs(Number(firstYear) - Number(secondYear)) !== 1) {
    throw new Error('Dùng hàng tiêu đề của mẫu CSV và nhập hai năm tài chính liền kề.')
  }
  const newestFirst = Number(firstYear) === year
  const values: Record<string, string> = {}
  for (const row of rows) {
    const [name, first, second] = csvRow(row, separator)
    const field = statementFields.find(item => item.label === name)
    if (!field || Object.hasOwn(values, field.key)) throw new Error('Kiểm tra tên hoặc dòng bị trùng trong CSV: ' + name)
    for (const value of [first, second]) {
      const parsed = parseStatementAmount(value)
      if (parsed !== null && !Number.isFinite(parsed)) throw new Error('Kiểm tra số liệu CSV ở mục ' + name + '.')
    }
    values[field.key] = newestFirst ? first : second
    values[field.key + '_lag1'] = newestFirst ? second : first
  }
  return { year, values }
}
