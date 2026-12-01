export const IMPORT_MAPPING_FIELDS = [
  ['date_column', 'Date', 'date'],
  ['description_column', 'Description', 'description'],
  ['amount_column', 'Amount', 'amount'],
  ['merchant_column', 'Merchant', 'merchant'],
  ['external_id_column', 'External ID', 'external_id'],
  ['category_column', 'Category', 'category'],
  ['kind_column', 'Kind', 'kind'],
  ['refund_reference_column', 'Refund reference', 'refund_reference'],
] as const

const REQUIRED_MAPPING_FIELDS = ['date_column', 'description_column', 'amount_column'] as const

export function suggestColumnMapping(headers: string[]): Record<string, string> {
  const mapping: Record<string, string> = {}
  for (const [field, , headerName] of IMPORT_MAPPING_FIELDS) {
    const match = headers.find((header) => header.trim().toLowerCase() === headerName)
    if (match) {
      mapping[field] = match
    }
  }
  return mapping
}

export function requiredMappingMissing(mapping: Record<string, string>): string[] {
  return REQUIRED_MAPPING_FIELDS.filter((field) => !mapping[field])
}

export function previewPageBounds(
  page: number,
  pageSize: number,
  rowTotal: number,
): { canPrevious: boolean; canNext: boolean } {
  return {
    canPrevious: page > 1,
    canNext: page * pageSize < rowTotal,
  }
}

export function categoryPatch(categoryId: string): { chosen_category_id: string } | { clear_category: true } {
  if (!categoryId) {
    return { clear_category: true }
  }
  return { chosen_category_id: categoryId }
}

export function formatCommitSummary(summary: {
  inserted: number
  excluded: number
  invalid: number
  total: number
}): string {
  return `Inserted ${summary.inserted}, excluded ${summary.excluded}, invalid ${summary.invalid}. Total ${summary.total}.`
}
