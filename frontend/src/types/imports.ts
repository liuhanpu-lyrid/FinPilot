export type ImportRow = {
  id: string
  row_no: number
  raw_data: Record<string, string> | null
  parsed_date: string | null
  parsed_amount_cents: number | null
  parsed_description: string | null
  parsed_merchant: string | null
  external_id: string | null
  suggested_kind: string | null
  chosen_kind: string | null
  suggested_category_id: string | null
  chosen_category_id: string | null
  duplicate_decision: string | null
  included: boolean
  review_state: string
  error_codes: string[]
  warnings: string[]
}

export type ImportBatch = {
  id: string
  account_id: string
  filename: string
  status: string
  total_rows: number
  valid_rows: number
  invalid_rows: number
  excluded_rows: number
  included_rows: number
  reupload_warning: boolean
  commit_eligible: boolean
  unresolved_duplicate_count: number
  unresolved_type_count: number
  invalid_selected_count: number
  rows: ImportRow[]
  page: number
  page_size: number
  row_total: number
}

export type CommitSummary = {
  inserted: number
  excluded: number
  invalid: number
  total: number
}

export type MerchantRule = {
  id: string
  merchant_pattern: string
  category_id: string
  priority: number
  is_active: boolean
}
