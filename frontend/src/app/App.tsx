import type { ReactNode } from 'react'
import { Route, Routes } from 'react-router-dom'

import { Shell } from '../components/Shell.tsx'
import { AdvisorPage } from '../pages/AdvisorPage.tsx'
import { BudgetsPage } from '../pages/BudgetsPage.tsx'
import { DashboardPage } from '../pages/DashboardPage.tsx'
import { SettingsPage } from '../pages/SettingsPage.tsx'
import { TransactionsPage } from '../pages/TransactionsPage.tsx'

export function App(): ReactNode {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<DashboardPage />} />
        <Route path="transactions" element={<TransactionsPage />} />
        <Route path="budgets" element={<BudgetsPage />} />
        <Route path="advisor" element={<AdvisorPage />} />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
    </Routes>
  )
}
