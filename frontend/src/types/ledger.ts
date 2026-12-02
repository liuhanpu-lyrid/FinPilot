export type Settings = {
  display_name: string
  currency: string
  timezone: string
  model_configured: boolean
  model_availability: 'not_configured' | 'configured'
  llm_provider: string
  llm_model: string
}

export type Account = {
  id: string
  name: string
  type: 'cash' | 'bank' | 'other'
  opening_balance_cents: number
  opening_balance_date: string
  is_active: boolean
  current_balance_cents: number
  balance_as_of: string
}

export type AccountList = {
  balance_as_of: string
  tracked_balance_cents: number
  accounts: Account[]
}

export type Category = {
  id: string
  name: string
  direction: 'income' | 'expense'
  is_system: boolean
  is_active: boolean
}

export type CategoryList = {
  items: Category[]
}

export type Transaction = {
  id: string
  account_id: string
  transacted_on: string
  kind: 'income' | 'expense' | 'refund' | 'transfer'
  amount_cents: number
  merchant: string | null
  description: string
  category_id: string | null
  classification_source: string
  review_status: string
  original_transaction_id: string | null
  transfer_group_id: string | null
  source: string
}

export type TransactionList = {
  items: Transaction[]
  page: number
  page_size: number
  total: number
}

export type Transfer = {
  transfer_group_id: string
  from_account_id: string
  to_account_id: string
  transacted_on: string
  amount_cents: number
  description: string
}