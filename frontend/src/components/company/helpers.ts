export type FinancialSectorType = 'bank' | 'securities' | 'insurance'

export function isFinancialSector(entityType: string | null | undefined): entityType is FinancialSectorType {
  return entityType === 'bank' || entityType === 'securities' || entityType === 'insurance'
}
