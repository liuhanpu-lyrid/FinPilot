export type EvidenceUnit = 'hkd_cents' | 'count' | 'percent_text' | 'boolean' | 'text'

export type EvidenceItem = {
  id: string
  source_tool: string
  metric: string
  amount_cents: number | null
  unit: EvidenceUnit
  currency: 'HKD' | null
  period_start: string | null
  period_end_exclusive: string | null
  period_label: string | null
  origin: 'ledger' | 'user_assumption' | 'historical_estimate' | 'simulation'
  confidence: 'actual' | 'low' | 'medium' | 'insufficient' | 'not_applicable'
  text_value: string | null
  assumptions: string[]
  warnings: string[]
}

export type DataPeriod = {
  source_tool: string
  start: string | null
  end_exclusive: string | null
  label: string
}

export type PrimaryPeriod = {
  start: string
  end_exclusive: string
}

export type ChatReply = {
  session_id: string
  reply: string
  grounding_status: 'grounded' | 'fallback' | 'unavailable'
  answer_kind: string
  evidence: EvidenceItem[]
  used_tools: string[]
  data_periods: DataPeriod[]
  data_period: PrimaryPeriod | null
  confidence: string
  assumptions: string[]
  warnings: string[]
  trace_id: string
  status: string
  fallback_reason?: string | null
}

export type AgentSession = {
  id: string
  title: string
  created_at: string
  updated_at: string
}

export type AgentMessage = {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: string
  created_at: string
  reply: ChatReply | null
}

export type AgentStatus = {
  provider: string
  model: string
  thinking: 'disabled' | 'enabled'
  availability: 'not_configured' | 'configured'
  credentials_present: boolean
}

export type TraceCall = {
  tool_name: string
  status: string
  duration_ms: number
  argument_keys: string[]
  result_summary: {
    metrics?: string[]
    row_count?: number
    truncated?: boolean
  }
}

export type AgentTrace = {
  trace_id: string
  provider: string
  model: string
  status: string
  duration_ms: number
  provider_request_count: number
  tool_round_count: number
  tool_call_count: number
  prompt_tokens: number | null
  completion_tokens: number | null
  total_tokens: number | null
  estimated_cost_usd: string | null
  estimated_cost_basis: string | null
  billed_cost_usd: string | null
  tool_calls: TraceCall[]
}
