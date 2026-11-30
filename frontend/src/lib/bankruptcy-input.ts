export function parseBankruptcyAmount(text: string): number | null {
  const value = text.trim().replaceAll('−', '-')
  if (!/^[+-]?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?$/.test(value)) return null
  const number = Number(value.replaceAll('.', '').replace(',', '.'))
  return Number.isFinite(number) && Math.abs(number) <= 1e18 ? number : null
}

export type BankruptcyFeature = { key: string; label: string; group: number; nonnegative: boolean }
export type BankruptcyMetrics = {
  n: number; positives: number; precision: number; recall: number; AP: number; ROC_AUC: number; F2: number
  confusion_matrix: number[][]
}
export type BankruptcyInfo = {
  model_version: string; winner: string; threshold: number; features: BankruptcyFeature[]; input_unit: string
  unit_label: string; unit_notice: string; unit_verified: boolean; metrics: BankruptcyMetrics
  split: { train: { target_max: number }; test: { target_min: number; target_max: number } }
  examples: { name: string; report_year: number; features: Record<string, number> }[]
}
export type BankruptcyResult = {
  score: number; prediction: number; threshold_used: number; model_version: string; target_year: number
  scope_warning: string; explanation_status: string; explanation_space: string; base_value: number | null
  contributions: { feature: string; label: string; value: number; contribution: number }[]
  data_warnings: string[]
}
