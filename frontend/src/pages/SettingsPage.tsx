import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { ConfirmDialog } from '../components/ui/ConfirmDialog.tsx'
import { MerchantRules } from '../features/rules/MerchantRules.tsx'
import { CoveragePanel } from '../features/monthCoverage/CoveragePanel.tsx'
import { invalidateFinance } from '../features/finance/invalidation.ts'
import { ApiError, apiRequest } from '../services/api.ts'
import type { Account, AccountList, CategoryList, Settings } from '../types/ledger.ts'
import { centsToDecimal, decimalToCents, formatHkd } from '../utils/money.ts'

function AccountBaselineEditor({
  account,
  onSaved,
  onError,
}: {
  account: Account
  onSaved: (message: string) => Promise<void>
  onError: (message: string) => void
}): ReactNode {
  const [opening, setOpening] = useState(centsToDecimal(account.opening_balance_cents))
  const [openingDate, setOpeningDate] = useState(account.opening_balance_date)
  const updateBaseline = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/accounts/${account.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          opening_balance_cents: decimalToCents(opening),
          opening_balance_date: openingDate,
        }),
      }),
    onSuccess: () => onSaved('Opening balance saved. The account balance was recalculated.'),
    onError: (reason: unknown) => {
      onError(reason instanceof ApiError ? reason.message : 'Could not update the opening balance')
    },
  })

  return (
    <form
      className="mt-3 grid gap-2 sm:grid-cols-[1fr_1fr_auto]"
      onSubmit={(event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        try {
          decimalToCents(opening)
        } catch (reason) {
          onError(reason instanceof Error ? reason.message : 'Invalid opening balance')
          return
        }
        updateBaseline.mutate()
      }}
    >
      <label className="text-sm">
        Revise opening balance (HK$)
        <input
          className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
          value={opening}
          onChange={(event) => setOpening(event.target.value)}
          inputMode="decimal"
          required
        />
      </label>
      <label className="text-sm">
        Revise opening date
        <input
          className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
          type="date"
          value={openingDate}
          onChange={(event) => setOpeningDate(event.target.value)}
          required
        />
      </label>
      <div className="flex items-end">
        <button
          className="rounded border border-teal px-3 py-2 text-teal disabled:opacity-60"
          type="submit"
          disabled={updateBaseline.isPending}
        >
          {updateBaseline.isPending ? 'Saving...' : 'Update baseline'}
        </button>
      </div>
      <p className="text-xs text-warning sm:col-span-3">
        Changing the opening balance or date recalculates this account balance. A date that would exclude an existing transaction is rejected.
      </p>
    </form>
  )
}

export function SettingsPage(): ReactNode {
  const queryClient = useQueryClient()
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: () => apiRequest<Settings>('/api/v1/settings'),
  })
  const accounts = useQuery({
    queryKey: ['accounts'],
    queryFn: () => apiRequest<AccountList>('/api/v1/accounts'),
  })
  const categories = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest<CategoryList>('/api/v1/categories'),
  })
  const [name, setName] = useState('Daily Bank Account')
  const [type, setType] = useState<'cash' | 'bank' | 'other'>('bank')
  const [opening, setOpening] = useState('0.00')
  const [openingDate, setOpeningDate] = useState('2026-08-31')
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [categoryName, setCategoryName] = useState('')
  const [categoryDirection, setCategoryDirection] = useState<'expense' | 'income'>('expense')
  const [pendingAccountId, setPendingAccountId] = useState<string | null>(null)

  const createCategory = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/categories', {
        method: 'POST',
        body: JSON.stringify({ name: categoryName.trim(), direction: categoryDirection }),
      }),
    onSuccess: async () => {
      setCategoryName('')
      setMessage('Category added.')
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not add the category')
    },
  })

  const createAccount = useMutation({
    mutationFn: () =>
      apiRequest('/api/v1/accounts', {
        method: 'POST',
        body: JSON.stringify({
          name,
          type,
          opening_balance_cents: decimalToCents(opening),
          opening_balance_date: openingDate,
        }),
      }),
    onSuccess: async () => {
      setMessage('Account saved.')
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof Error ? reason.message : 'Could not save the account')
    },
  })

  const changeActive = useMutation({
    mutationFn: (input: { id: string; isActive: boolean }) =>
      apiRequest(`/api/v1/accounts/${input.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: input.isActive }),
      }),
    onSuccess: async () => {
      await invalidateFinance(queryClient)
    },
  })

  const removeAccount = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/accounts/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      setMessage('Account deleted.')
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not delete the account')
    },
  })

  function submitAccount(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    setError(null)
    try {
      decimalToCents(opening)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Invalid opening balance')
      return
    }
    createAccount.mutate()
  }

  const pendingAccount = accounts.data?.accounts.find((account) => account.id === pendingAccountId)

  return (
    <div className="space-y-6">
      {pendingAccount ? (
        <ConfirmDialog
          title="Delete account"
          message={`Delete ${pendingAccount.name}? Accounts with transactions cannot be deleted.`}
          confirmLabel="Delete"
          onCancel={() => setPendingAccountId(null)}
          onConfirm={() => {
            const id = pendingAccount.id
            setPendingAccountId(null)
            removeAccount.mutate(id)
          }}
        />
      ) : null}
      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-2xl font-semibold">Settings</h1>
        {settings.isPending ? <p className="mt-3">Loading settings...</p> : null}
        {settings.isError ? (
          <p className="mt-3 text-danger" role="alert">
            Settings could not be loaded.
          </p>
        ) : null}
        {settings.data ? (
          <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-slate-500">Currency</dt>
              <dd>{settings.data.currency}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Timezone</dt>
              <dd>{settings.data.timezone}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Model configured</dt>
              <dd>{settings.data.model_configured ? 'True' : 'False'}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Model availability</dt>
              <dd>{settings.data.model_availability === 'configured' ? 'Configured' : 'Not configured'}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Model provider</dt>
              <dd>{settings.data.llm_provider}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Model name</dt>
              <dd>{settings.data.llm_model}</dd>
            </div>
            <div>
              <dt className="text-slate-500">Tracked balance</dt>
              <dd>
                {accounts.data
                  ? `${formatHkd(accounts.data.tracked_balance_cents)} as of ${accounts.data.balance_as_of}`
                  : 'Loading balance...'}
              </dd>
            </div>
          </dl>
        ) : null}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-lg font-semibold">Accounts</h2>
        <form className="mt-4 grid gap-3 md:grid-cols-2" onSubmit={submitAccount}>
          <label className="text-sm">
            Name
            <input
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
              minLength={1}
              maxLength={80}
            />
          </label>
          <label className="text-sm">
            Type
            <select
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={type}
              onChange={(event) => setType(event.target.value as 'cash' | 'bank' | 'other')}
            >
              <option value="bank">Bank</option>
              <option value="cash">Cash</option>
              <option value="other">Other</option>
            </select>
          </label>
          <label className="text-sm">
            Opening balance (HK$)
            <input
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={opening}
              onChange={(event) => setOpening(event.target.value)}
              inputMode="decimal"
              required
            />
          </label>
          <label className="text-sm">
            Opening date
            <input
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              type="date"
              value={openingDate}
              onChange={(event) => setOpeningDate(event.target.value)}
              required
            />
          </label>
          <div className="md:col-span-2">
            <button
              className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
              type="submit"
              disabled={createAccount.isPending}
            >
              {createAccount.isPending ? 'Saving...' : 'Save account'}
            </button>
          </div>
        </form>
        {message ? <p className="mt-3 text-sm text-teal">{message}</p> : null}
        {error ? (
          <p className="mt-3 text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        {accounts.isPending ? <p className="mt-4">Loading accounts...</p> : null}
        {accounts.isError ? (
          <p className="mt-4 text-danger" role="alert">
            Accounts could not be loaded.
          </p>
        ) : null}
        {accounts.data && accounts.data.accounts.length === 0 ? (
          <p className="mt-4 text-sm text-slate-600">No accounts yet.</p>
        ) : null}
        {accounts.data && accounts.data.accounts.length > 0 ? (
          <ul className="mt-4 divide-y divide-slate-200">
            {accounts.data.accounts.map((account) => (
              <li key={account.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <p className="font-medium">
                    {account.name} · {account.type}
                    {account.is_active ? '' : ' · inactive'}
                  </p>
                  <p className="text-slate-600">
                    Opening {formatHkd(account.opening_balance_cents)} on {account.opening_balance_date}
                  </p>
                  <p>Balance {formatHkd(account.current_balance_cents)}</p>
                  <AccountBaselineEditor
                    key={`${account.id}-${account.opening_balance_cents}-${account.opening_balance_date}`}
                    account={account}
                    onSaved={async (saved) => {
                      setMessage(saved)
                      setError(null)
                      await invalidateFinance(queryClient)
                    }}
                    onError={(savedError) => {
                      setMessage(null)
                      setError(savedError)
                    }}
                  />
                </div>
                <div className="flex gap-2">
                  <button
                    className="rounded border border-slate-300 px-3 py-1"
                    type="button"
                    onClick={() => changeActive.mutate({ id: account.id, isActive: !account.is_active })}
                  >
                    {account.is_active ? 'Deactivate' : 'Activate'}
                  </button>
                  <button
                    className="rounded border border-danger px-3 py-1 text-danger"
                    type="button"
                    onClick={() => setPendingAccountId(account.id)}
                  >
                    Delete
                  </button>
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-lg font-semibold">Categories</h2>
        <form
          className="mt-4 grid gap-3 md:grid-cols-[1fr_180px_auto]"
          onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            createCategory.mutate()
          }}
        >
          <label className="text-sm">
            Name
            <input
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={categoryName}
              onChange={(event) => setCategoryName(event.target.value)}
              maxLength={80}
              required
            />
          </label>
          <label className="text-sm">
            Direction
            <select
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={categoryDirection}
              onChange={(event) => setCategoryDirection(event.target.value as 'expense' | 'income')}
            >
              <option value="expense">Expense</option>
              <option value="income">Income</option>
            </select>
          </label>
          <div className="flex items-end">
            <button
              className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
              type="submit"
              disabled={createCategory.isPending}
            >
              {createCategory.isPending ? 'Saving...' : 'Add category'}
            </button>
          </div>
        </form>
        {categories.isPending ? <p className="mt-3">Loading categories...</p> : null}
        {categories.isError ? (
          <p className="mt-3 text-danger" role="alert">
            Categories could not be loaded.
          </p>
        ) : null}
        {categories.data ? (
          <ul className="mt-3 grid gap-1 text-sm sm:grid-cols-2">
            {categories.data.items.map((category) => (
              <li key={category.id}>
                {category.name} · {category.direction}
              </li>
            ))}
          </ul>
        ) : null}
      </section>
      <CoveragePanel />
      <MerchantRules categories={categories.data?.items ?? []} />
    </div>
  )
}
