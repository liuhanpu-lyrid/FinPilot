import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { formatHkd } from '../../utils/money.ts'
import { confidenceLabel, missingReason, moneyOrUnavailable, warningLabel } from './display.ts'
import { fetchForecast, forecastKey } from './goals.ts'

export function ForecastPanel(): ReactNode {
  const [horizon, setHorizon] = useState(6)
  const forecast = useQuery({
    queryKey: forecastKey(horizon),
    queryFn: () => fetchForecast(horizon),
  })

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Cash flow forecast</h2>
          <p className="mt-2 text-sm text-slate-600">
            Historical mean baseline. The chart uses the projected balances returned by the API.
          </p>
        </div>
        <label className="text-sm">
          Horizon
          <select
            className="mt-1 block rounded border border-slate-300 px-3 py-2"
            value={horizon}
            onChange={(event) => setHorizon(Number(event.target.value))}
          >
            {Array.from({ length: 12 }, (_item, index) => index + 1).map((months) => (
              <option key={months} value={months}>
                {months} month{months === 1 ? '' : 's'}
              </option>
            ))}
          </select>
        </label>
      </div>
      {forecast.isPending ? <p className="mt-4">Loading forecast...</p> : null}
      {forecast.isError ? (
        <p className="mt-4 text-danger" role="alert">
          The forecast could not be loaded.
        </p>
      ) : null}
      {forecast.data ? (
        <div className="mt-4 space-y-4">
          <p className="text-sm">
            {confidenceLabel(forecast.data.confidence, forecast.data.status)} · sample size {forecast.data.sample_size} · method{' '}
            {forecast.data.method}
          </p>
          <p className="text-sm text-slate-600">
            As of {forecast.data.as_of}. Opening tracked balance {formatHkd(forecast.data.opening_balance_cents)}. First forecast month{' '}
            {forecast.data.forecast_start_month}. Expected monthly surplus {moneyOrUnavailable(forecast.data.mean_surplus_cents)}.
          </p>
          {forecast.data.missing_months.length > 0 ? (
            <ul className="text-sm text-slate-600">
              {forecast.data.missing_months.map((month) => (
                <li key={month.month}>
                  {month.month}: {missingReason(month.reason)}
                </li>
              ))}
            </ul>
          ) : null}
          {forecast.data.status === 'insufficient_data' || forecast.data.months === null ? (
            <div className="rounded border border-slate-200 p-4 text-sm">
              <p>insufficient_data. There is no eligible historical month, so no forecast amounts are shown.</p>
              <Link className="mt-2 inline-block underline" to="/settings">
                Confirm month coverage in Settings
              </Link>
            </div>
          ) : (
            <>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={forecast.data.months}>
                    <CartesianGrid strokeDasharray="3 3" />
                    <XAxis dataKey="month" />
                    <YAxis width={96} tickFormatter={(value: number) => (Number.isSafeInteger(value) ? formatHkd(value) : '')} />
                    <Tooltip
                      formatter={(value) => {
                        const cents = typeof value === 'number' ? value : Number(value)
                        return Number.isSafeInteger(cents) ? formatHkd(cents) : ''
                      }}
                    />
                    <Line type="monotone" dataKey="projected_balance_cents" name="Projected balance" stroke="#0f766e" dot />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <caption className="mb-2 text-left font-medium">Forecast amounts</caption>
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500">
                      <th className="py-2 pr-3 font-medium">Month</th>
                      <th className="py-2 pr-3 font-medium">Expected surplus</th>
                      <th className="py-2 font-medium">Projected balance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {forecast.data.months.map((month) => (
                      <tr key={month.month} className="border-b border-slate-100">
                        <td className="py-2 pr-3">{month.month}</td>
                        <td className="py-2 pr-3">{formatHkd(month.expected_surplus_cents)}</td>
                        <td className="py-2">{formatHkd(month.projected_balance_cents)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {forecast.data.warnings.length > 0 ? (
            <ul className="space-y-1 text-sm">
              {forecast.data.warnings.map((warning) => (
                <li key={warning}>{warningLabel(warning)}</li>
              ))}
            </ul>
          ) : null}
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
            {forecast.data.assumptions.map((assumption) => (
              <li key={assumption}>{assumption}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  )
}
