import type { ReactNode } from 'react'

import { confidenceLabel, evidenceAmount, metricLabel, originLabel, periodText } from './display.ts'
import type { EvidenceItem } from './types.ts'

export function EvidenceCards({ evidence }: { evidence: EvidenceItem[] }): ReactNode {
  const visible = evidence.filter((item) => item.unit === 'hkd_cents' || item.text_value)
  if (visible.length === 0) {
    return null
  }
  return (
    <div className="mt-3 grid gap-2 sm:grid-cols-2">
      {visible.slice(0, 8).map((item) => {
        const amount = evidenceAmount(item)
        return (
          <article key={item.id} className="rounded-md border border-slate-200 bg-slate-50 p-3 text-sm">
            <p className="text-slate-500">{metricLabel(item.metric)}</p>
            <p className="mt-1 text-base font-semibold" data-testid="evidence-amount">
              {amount ?? item.text_value}
            </p>
            <p className="mt-1 text-xs text-slate-600">
              {originLabel(item.origin)} · {confidenceLabel(item.confidence)}
            </p>
            {periodText(item) ? <p className="text-xs text-slate-600">{periodText(item)}</p> : null}
            {item.period_label && item.unit === 'hkd_cents' ? (
              <p className="text-xs text-slate-600">{item.period_label}</p>
            ) : null}
          </article>
        )
      })}
    </div>
  )
}

export function ReplyText({ text }: { text: string }): ReactNode {
  return <p className="whitespace-pre-wrap">{text}</p>
}
