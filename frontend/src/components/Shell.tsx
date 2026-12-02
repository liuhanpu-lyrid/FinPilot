import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { NavLink, Outlet } from 'react-router-dom'

import { fetchHealth } from '../services/api.ts'
import { healthMessage } from '../utils/health.ts'

const NAVIGATION = [
  { to: '/', label: 'Dashboard', end: true },
  { to: '/transactions', label: 'Transactions', end: false },
  { to: '/budgets', label: 'Budgets & Goals', end: false },
  { to: '/advisor', label: 'AI Advisor', end: false },
  { to: '/settings', label: 'Settings', end: false },
]

export function Shell(): ReactNode {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: fetchHealth,
    retry: 1,
  })
  const state = health.isPending ? 'loading' : health.isError ? 'error' : 'success'
  const message = healthMessage(state, health.data?.status)

  return (
    <div className="min-h-svh bg-canvas text-navy md:grid md:grid-cols-[240px_1fr]">
      <a className="sr-only focus:not-sr-only focus:absolute focus:z-30 focus:m-2 focus:rounded-md focus:bg-white focus:px-3 focus:py-2" href="#main">
        Skip to content
      </a>
      <aside className="border-b border-slate-200 bg-white md:border-b-0 md:border-r">
        <div className="px-4 py-5">
          <p className="text-xs font-semibold tracking-wide text-teal uppercase">FinPilot AI</p>
          <p className="mt-1 text-sm text-muted">Local HKD ledger</p>
        </div>
        <nav aria-label="Primary" className="flex gap-2 overflow-x-auto px-3 pb-4 md:flex-col">
          {NAVIGATION.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `inline-flex min-h-11 items-center rounded-md px-3 py-2 text-sm whitespace-nowrap ${
                  isActive ? 'bg-teal font-semibold text-white' : 'text-navy hover:bg-slate-100'
                }`
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <div className="flex min-w-0 flex-col">
        <header className="border-b border-slate-200 bg-white px-4 py-3 md:px-8">
          <p role="status" className={health.isError ? 'text-sm text-danger' : 'text-sm text-slate-700'}>
            {message}
            {health.isError ? '. Start the backend on 127.0.0.1:8000 and refresh.' : ''}
          </p>
        </header>
        <main id="main" className="px-4 py-6 md:px-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
