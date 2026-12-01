import type { ReactNode } from 'react'

import { formatHkd } from '../../utils/money.ts'
import type { Portfolio as PortfolioSummaryData } from '../../types/planning.ts'
import { confidenceLabel, feasibilityLabel, missingReason, moneyOrUnavailable, warningLabel } from './display.ts'

export function PortfolioSummary({ portfolio }: { portfolio: PortfolioSummaryData }): ReactNode {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <h2 className="text-lg font-semibold">Shared savings capacity</h2>
      <p className="mt-2 text-sm text-slate-600">
        Active goals share one historical capacity. Allocated amounts are reservations and stay separate from the tracked balance.
      </p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Figure label="Monthly requirement" value={formatHkd(portfolio.active_required_per_month_cents)} />
        <Figure label="Shared capacity" value={moneyOrUnavailable(portfolio.shared_capacity_cents)} />
        <Figure label="Combined gap" value={moneyOrUnavailable(portfolio.aggregate_gap_cents)} />
        <Figure
          label="Together"
          value={
            portfolio.active_required_per_month_cents === 0
              ? 'No active monthly requirement'
              : feasibilityLabel(portfolio.jointly_feasible)
          }
        />
        <Figure label="Total allocated" value={formatHkd(portfolio.total_allocated_cents)} />
        <Figure label={`Tracked balance as of ${portfolio.as_of}`} value={formatHkd(portfolio.tracked_balance_cents)} />
        <Figure label="History" value={confidenceLabel(portfolio.confidence, portfolio.status)} />
        <Figure label="Eligible months" value={String(portfolio.sample_size)} />
      </div>
      {portfolio.allocation_exceeds_balance ? (
        <p className="mt-3 text-sm text-danger" role="status">
          Allocated savings are higher than the tracked balance.
        </p>
      ) : null}
      {portfolio.basis_months.length > 0 ? (
        <p className="mt-3 text-sm text-slate-600">
          Basis months: {portfolio.basis_months.map((month) => month.month).join(', ')}
        </p>
      ) : null}
      {portfolio.missing_months.length > 0 ? (
        <ul className="mt-2 text-sm text-slate-600">
          {portfolio.missing_months.map((month) => (
            <li key={month.month}>
              {month.month}: {missingReason(month.reason)}
            </li>
          ))}
        </ul>
      ) : null}
      {portfolio.warnings.length > 0 ? (
        <ul className="mt-3 space-y-1 text-sm">
          {portfolio.warnings.map((warning) => (
            <li key={warning}>{warningLabel(warning)}</li>
          ))}
        </ul>
      ) : null}
      <details className="mt-3 text-sm">
        <summary>Assumptions</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5 text-slate-600">
          {portfolio.assumptions.map((assumption) => (
            <li key={assumption}>{assumption}</li>
          ))}
        </ul>
      </details>
    </section>
  )
}

function Figure({ label, value }: { label: string; value: string }): ReactNode {
  return (
    <div className="rounded border border-slate-200 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-sm font-semibold">{value}</p>
    </div>
  )
}
