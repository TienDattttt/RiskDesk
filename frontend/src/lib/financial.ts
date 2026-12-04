import type { Schema } from './api'

export type FiscalRow = Schema<'CompanyFinancialYear'>
type Financials = Schema<'ReportedFinancials'>
export type Amount = Exclude<keyof Financials, 'exchange' | 'entity_type'>

export const statementNames = {
  earnings: 'Kết quả kinh doanh',
  balance: 'Cân đối kế toán',
  cash: 'Lưu chuyển tiền tệ',
}

export const statementFields = {
  earnings: ['revenue', 'cost_of_sales', 'gross_profit', 'selling_expenses', 'admin_expenses', 'interest_expense', 'ebit', 'pretax_income', 'net_income'],
  balance: ['total_assets', 'current_assets', 'cash', 'inventories', 'fixed_assets', 'liabilities', 'current_liabilities', 'long_term_liabilities', 'equity', 'separate_noncontrolling_interest', 'retained_earnings'],
  cash: ['cfo', 'cfi', 'cff', 'capital_expenditure', 'net_cash_flow', 'starting_cash', 'ending_cash'],
} as const satisfies Record<keyof typeof statementNames, readonly Amount[]>

export const financialNames: Record<Amount, string> = {
  revenue: 'Doanh thu thuần', net_income: 'Lợi nhuận sau thuế', ebit: 'Lợi nhuận trước lãi vay và thuế',
  cost_of_sales: 'Giá vốn hàng bán', gross_profit: 'Lợi nhuận gộp',
  selling_expenses: 'Chi phí bán hàng', admin_expenses: 'Chi phí quản lý doanh nghiệp',
  interest_expense: 'Chi phí lãi vay', pretax_income: 'Lợi nhuận trước thuế',
  total_assets: 'Tổng tài sản', current_assets: 'Tài sản ngắn hạn', liabilities: 'Nợ phải trả',
  long_term_liabilities: 'Nợ dài hạn', inventories: 'Hàng tồn kho ròng', fixed_assets: 'Tài sản cố định',
  current_liabilities: 'Nợ ngắn hạn', equity: 'Vốn chủ sở hữu', separate_noncontrolling_interest: 'Lợi ích cổ đông không kiểm soát', retained_earnings: 'Lợi nhuận giữ lại',
  cfo: 'Dòng tiền từ kinh doanh', cfi: 'Dòng tiền từ đầu tư', cff: 'Dòng tiền từ tài chính', cash: 'Tiền và tương đương tiền',
  capital_expenditure: 'Chi mua sắm, xây dựng tài sản dài hạn', net_cash_flow: 'Lưu chuyển tiền thuần trong kỳ',
  starting_cash: 'Tiền và tương đương tiền đầu kỳ', ending_cash: 'Tiền và tương đương tiền cuối kỳ',
}

export const companyTypes = {
  non_financial: 'Doanh nghiệp phi tài chính', bank: 'Ngân hàng', insurance: 'Bảo hiểm',
  securities: 'Chứng khoán', unknown: null,
}

export function financialRatio(numerator?: number | null, denominator?: number | null) {
  if (numerator == null || denominator == null || denominator <= 0) return null
  const value = numerator / denominator
  return Number.isFinite(value) ? value : null
}

export function yearOverYear(current?: number | null, previous?: number | null) {
  const relative = financialRatio(current, previous)
  return relative == null ? null : relative - 1
}

export const keyRatios = [
  { key: 'gross_margin', label: 'Biên lợi nhuận gộp', unit: '%', value: (row?: Financials | null) => financialRatio(row?.gross_profit, row?.revenue) },
  { key: 'net_margin', label: 'Biên lợi nhuận ròng', unit: '%', value: (row?: Financials | null) => financialRatio(row?.net_income, row?.revenue) },
  { key: 'debt_to_assets', label: 'Nợ phải trả / Tổng tài sản', unit: '%', value: (row?: Financials | null) => financialRatio(row?.liabilities, row?.total_assets) },
  { key: 'current_ratio', label: 'Hệ số thanh toán hiện hành', unit: 'lần', value: (row?: Financials | null) => financialRatio(row?.current_assets, row?.current_liabilities) },
] as const

export const maxComparisonCompanies = 4

export function comparisonTickers(input: string) {
  return [...new Set(input.split(',').map(value => value.trim().toUpperCase()).filter(value => /^[A-Z0-9][A-Z0-9._-]{0,19}$/.test(value)))]
    .slice(0, maxComparisonCompanies)
}

export function normalizeInterestExpense(raw: number | null | undefined): number | null {
  if (raw == null || !Number.isFinite(raw)) return null
  if (raw === 0) return 0
  return raw < 0 ? -raw : raw
}

export function decree155Status(
  reg: Schema<'RegulatoryFlags'> | null | undefined,
  financialSector = false,
) {
  if (financialSector || reg?.status === 'excluded_financial') {
    return { tone: 'clear' as const, label: 'Ngoài phạm vi' }
  }
  if (!reg || reg.status === 'insufficient_data') {
    return { tone: 'clear' as const, label: 'Không có dữ liệu' }
  }
  if (reg.decree_155_delisting_risk) {
    return { tone: 'delisting' as const, label: 'Nguy cơ hủy niêm yết' }
  }
  if (reg.negative_equity || reg.accumulated_loss || reg.consecutive_losses_2y || reg.consecutive_losses_3y) {
    return { tone: 'watch' as const, label: 'Dấu hiệu theo dõi' }
  }
  return { tone: 'clear' as const, label: 'Không có' }
}

export function sameScoreBasis(rows: FiscalRow[]) {
  const scored = rows.filter(row => row.ml_score != null)
  return scored.length < 2 || (scored.every(row => !!row.model_version) && new Set(scored.map(row => row.model_version)).size === 1)
}
