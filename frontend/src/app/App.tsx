import type { ReactNode } from 'react'
import { Route, Routes } from 'react-router-dom'

import { Shell } from '../components/Shell.tsx'
import { PlaceholderPage } from '../pages/PlaceholderPage.tsx'
import { SettingsPage } from '../pages/SettingsPage.tsx'
import { TransactionsPage } from '../pages/TransactionsPage.tsx'

export function App(): ReactNode {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route
          index
          element={
            <PlaceholderPage
              title="Dashboard"
              description="Financial overview is not implemented yet. The header shows the live result of GET /health."
            />
          }
        />
        <Route path="transactions" element={<TransactionsPage />} />
        <Route
          path="budgets"
          element={
            <PlaceholderPage
              title="Budgets & Goals"
              description="Budgets, savings goals, and forecasts are not implemented yet."
            />
          }
        />
        <Route
          path="advisor"
          element={
            <PlaceholderPage
              title="AI Advisor"
              description="The advisor is not implemented yet. Finance features do not require a model key."
            />
          }
        />
        <Route path="settings" element={<SettingsPage />} />
      </Route>
    </Routes>
  )
}
