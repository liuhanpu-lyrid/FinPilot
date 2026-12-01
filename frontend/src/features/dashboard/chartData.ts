export type GrossCategory = {
  name: string
  gross_expense_cents: number
}

export function grossExpenseSlices<T extends GrossCategory>(categories: T[]): T[] {
  return categories.filter((category) => category.gross_expense_cents > 0)
}

export function usageLabel(usagePercent: string): string {
  return `${usagePercent}%`
}

export function nextMonthStart(month: string): string {
  const [yearText, monthText] = month.split('-')
  const year = Number(yearText)
  const monthNumber = Number(monthText)
  if (monthNumber === 12) {
    return `${year + 1}-01-01`
  }
  return `${year}-${String(monthNumber + 1).padStart(2, '0')}-01`
}

export function previousMonth(month: string): string {
  const [yearText, monthText] = month.split('-')
  const year = Number(yearText)
  const monthNumber = Number(monthText)
  if (monthNumber === 1) {
    return `${year - 1}-12`
  }
  return `${year}-${String(monthNumber - 1).padStart(2, '0')}`
}
