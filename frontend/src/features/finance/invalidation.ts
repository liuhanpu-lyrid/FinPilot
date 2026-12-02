import type { QueryClient } from '@tanstack/react-query'

export const FINANCE_QUERY_KEYS = [
  'transactions',
  'accounts',
  'categories',
  'dashboard',
  'analytics',
  'budgets',
  'coverage',
  'goals',
  'forecasts',
] as const

export async function invalidateFinance(queryClient: QueryClient): Promise<void> {
  await Promise.all(FINANCE_QUERY_KEYS.map((key) => queryClient.invalidateQueries({ queryKey: [key] })))
}
