import { lazy, Suspense, type ReactNode } from 'react'
import { Route, Routes } from 'react-router-dom'

import { Shell } from '../components/Shell.tsx'
import { AdvisorPage } from '../pages/AdvisorPage.tsx'
import { SettingsPage } from '../pages/SettingsPage.tsx'
import { TransactionsPage } from '../pages/TransactionsPage.tsx'

const DashboardPage = lazy(() =>
  import('../pages/DashboardPage.tsx').then((module) => ({ default: module.DashboardPage })),
)
const BudgetsPage = lazy(() =>
  import('../pages/BudgetsPage.tsx').then((module) => ({ default: module.BudgetsPage })),
)

export function App(): ReactNode {
  return (
    <Suspense fallback={<p className="text-sm text-slate-600">Loading page...</p>}>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<DashboardPage />} />
          <Route path="transactions" element={<TransactionsPage />} />
          <Route path="budgets" element={<BudgetsPage />} />
          <Route path="advisor" element={<AdvisorPage />} />
          <Route path="settings" element={<SettingsPage />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
