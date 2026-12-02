import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'

import { ConfirmDialog } from '../components/ui/ConfirmDialog.tsx'
import { invalidateFinance } from '../features/finance/invalidation.ts'
import { ApiError, apiRequest } from '../services/api.ts'
import type { AccountList, CategoryList, Transaction, TransactionList, Transfer } from '../types/ledger.ts'
import { ImportWizard } from '../features/import/ImportWizard.tsx'
import { centsToDecimal, decimalToCents, formatHkd } from '../utils/money.ts'

type Kind = 'income' | 'expense' | 'refund'

export function TransactionsPage(): ReactNode {
  const queryClient = useQueryClient()
  const accounts = useQuery({
    queryKey: ['accounts'],
    queryFn: () => apiRequest<AccountList>('/api/v1/accounts'),
  })
  const categories = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest<CategoryList>('/api/v1/categories'),
  })
  const [searchParams, setSearchParams] = useSearchParams()
  const [accountId, setAccountId] = useState('')
  const [kindFilter, setKindFilter] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const categoryFilter = searchParams.get('category_id') ?? ''
  const startDate = searchParams.get('start_date') ?? ''
  const endDate = searchParams.get('end_date') ?? ''
  const transactions = useQuery({
    queryKey: ['transactions', page, accountId, kindFilter, search, categoryFilter, startDate, endDate],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page), page_size: '20', sort: 'transacted_on', direction: 'desc' })
      if (accountId) params.set('account_id', accountId)
      if (kindFilter) params.set('kind', kindFilter)
      if (search.trim()) params.set('q', search.trim())
      if (categoryFilter) params.set('category_id', categoryFilter)
      if (startDate) params.set('start_date', startDate)
      if (endDate) params.set('end_date', endDate)
      return apiRequest<TransactionList>(`/api/v1/transactions?${params.toString()}`)
    },
  })

  const [kind, setKind] = useState<Kind>('expense')
  const [txAccount, setTxAccount] = useState('')
  const [date, setDate] = useState('')
  const [amount, setAmount] = useState('')
  const [description, setDescription] = useState('')
  const [merchant, setMerchant] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [originalId, setOriginalId] = useState('')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const [fromAccount, setFromAccount] = useState('')
  const [toAccount, setToAccount] = useState('')
  const [transferDate, setTransferDate] = useState('')
  const [transferAmount, setTransferAmount] = useState('')
  const [transferDescription, setTransferDescription] = useState('Internal transfer')
  const [editingTransferGroupId, setEditingTransferGroupId] = useState<string | null>(null)
  const [pendingDelete, setPendingDelete] = useState<Transaction | null>(null)

  const refreshLedger = async (): Promise<void> => {
    await invalidateFinance(queryClient)
  }

  function setDrilldown(key: 'category_id' | 'start_date' | 'end_date', value: string): void {
    const next = new URLSearchParams(searchParams)
    if (value) next.set(key, value)
    else next.delete(key)
    setSearchParams(next)
    setPage(1)
  }

  const saveTransaction = useMutation({
    mutationFn: async () => {
      const parsed = decimalToCents(amount)
      const signed = kind === 'expense' ? -Math.abs(parsed) : Math.abs(parsed)
      const payload = {
        account_id: txAccount,
        transacted_on: date,
        kind,
        amount_cents: signed,
        description,
        merchant: merchant.trim() ? merchant.trim() : null,
        category_id: kind === 'refund' ? null : categoryId,
        original_transaction_id: kind === 'refund' ? originalId : null,
      }
      if (editingId) {
        return apiRequest(`/api/v1/transactions/${editingId}`, {
          method: 'PATCH',
          body: JSON.stringify({
            transacted_on: date,
            amount_cents: signed,
            description,
            merchant: merchant.trim() ? merchant.trim() : null,
            ...(kind === 'refund' ? {} : { category_id: categoryId }),
          }),
        })
      }
      return apiRequest('/api/v1/transactions', { method: 'POST', body: JSON.stringify(payload) })
    },
    onSuccess: async () => {
      setMessage(editingId ? 'Transaction updated.' : 'Transaction saved.')
      setError(null)
      setAmount('')
      setDescription('')
      setMerchant('')
      setEditingId(null)
      await refreshLedger()
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not save the transaction')
    },
  })

  const removeTransaction = useMutation({
    mutationFn: (transaction: Transaction) => {
      if (transaction.kind === 'transfer' && transaction.transfer_group_id) {
        return apiRequest(`/api/v1/transfers/${transaction.transfer_group_id}`, { method: 'DELETE' })
      }
      return apiRequest(`/api/v1/transactions/${transaction.id}`, { method: 'DELETE' })
    },
    onSuccess: async () => {
      setMessage('Transaction deleted.')
      setError(null)
      await refreshLedger()
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not delete the transaction')
    },
  })

  const saveTransfer = useMutation({
    mutationFn: () => {
      const amountCents = Math.abs(decimalToCents(transferAmount))
      const changes = {
        transacted_on: transferDate,
        amount_cents: amountCents,
        description: transferDescription,
      }
      if (editingTransferGroupId) {
        return apiRequest<Transfer>(`/api/v1/transfers/${editingTransferGroupId}`, {
          method: 'PATCH',
          body: JSON.stringify(changes),
        })
      }
      return apiRequest<Transfer>('/api/v1/transfers', {
        method: 'POST',
        body: JSON.stringify({
          from_account_id: fromAccount,
          to_account_id: toAccount,
          ...changes,
        }),
      })
    },
    onSuccess: async () => {
      setMessage(editingTransferGroupId ? 'Transfer updated on both accounts.' : 'Transfer saved to both accounts.')
      setError(null)
      setTransferAmount('')
      setEditingTransferGroupId(null)
      await refreshLedger()
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not save the transfer')
    },
  })

  async function beginTransferEdit(groupId: string): Promise<void> {
    try {
      const transfer = await apiRequest<Transfer>(`/api/v1/transfers/${groupId}`)
      setEditingTransferGroupId(transfer.transfer_group_id)
      setFromAccount(transfer.from_account_id)
      setToAccount(transfer.to_account_id)
      setTransferDate(transfer.transacted_on)
      setTransferAmount(centsToDecimal(transfer.amount_cents))
      setTransferDescription(transfer.description)
      setEditingId(null)
      setError(null)
    } catch (reason) {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not load the transfer')
    }
  }

  function resetTransferForm(): void {
    setEditingTransferGroupId(null)
    setFromAccount('')
    setToAccount('')
    setTransferDate('')
    setTransferAmount('')
    setTransferDescription('Internal transfer')
  }

  function submitTransaction(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (!txAccount) {
      setError('Choose an account')
      return
    }
    saveTransaction.mutate()
  }

  const direction = kind === 'income' ? 'income' : 'expense'
  const categoryOptions = categories.data?.items.filter((category) => category.direction === direction) ?? []
  const accountName = new Map(accounts.data?.accounts.map((account) => [account.id, account.name]) ?? [])

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-2xl font-semibold">Transactions</h1>
        <div className="mt-4">
          <ImportWizard />
        </div>
        <p className="mt-4 text-sm text-slate-600">Amounts are saved in HKD cents.</p>
        <form className="mt-4 grid gap-3 md:grid-cols-4" onSubmit={submitTransaction}>
          <label className="text-sm">
            Account
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={txAccount} onChange={(event) => setTxAccount(event.target.value)} required>
              <option value="">Select</option>
              {accounts.data?.accounts.filter((account) => account.is_active).map((account) => (
                <option key={account.id} value={account.id}>{account.name}</option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            Kind
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={kind} onChange={(event) => setKind(event.target.value as Kind)} disabled={editingId !== null}>
              <option value="expense">Expense</option>
              <option value="income">Income</option>
              <option value="refund">Refund</option>
            </select>
          </label>
          <label className="text-sm">
            Date
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" type="date" value={date} onChange={(event) => setDate(event.target.value)} required />
          </label>
          <label className="text-sm">
            Amount (HK$)
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={amount} onChange={(event) => setAmount(event.target.value)} inputMode="decimal" required />
          </label>
          <label className="text-sm md:col-span-2">
            Description
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={description} onChange={(event) => setDescription(event.target.value)} required maxLength={500} />
          </label>
          <label className="text-sm">
            Merchant
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={merchant} onChange={(event) => setMerchant(event.target.value)} maxLength={120} />
          </label>
          {kind === 'refund' ? (
            <label className="text-sm">
              Original expense ID
              <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={originalId} onChange={(event) => setOriginalId(event.target.value)} required />
            </label>
          ) : (
            <label className="text-sm">
              Category
              <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={categoryId} onChange={(event) => setCategoryId(event.target.value)} required>
                <option value="">Select</option>
                {categoryOptions.map((category) => (
                  <option key={category.id} value={category.id}>{category.name}</option>
                ))}
              </select>
            </label>
          )}
          <div className="md:col-span-4">
            <button className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60" type="submit" disabled={saveTransaction.isPending}>
              {saveTransaction.isPending ? 'Saving...' : editingId ? 'Update transaction' : 'Add transaction'}
            </button>
          </div>
        </form>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-lg font-semibold">Transfer</h2>
        <p className="mt-2 text-sm text-slate-600">
          {editingTransferGroupId
            ? 'Editing updates both legs together. The two accounts stay as they were when the transfer was created.'
            : 'A transfer is saved as a pair. The accounts cannot be changed later; edit the date, amount, or description instead.'}
        </p>
        <form
          className="mt-4 grid gap-3 md:grid-cols-4"
          onSubmit={(event) => {
            event.preventDefault()
            try {
              decimalToCents(transferAmount)
            } catch (reason) {
              setMessage(null)
              setError(reason instanceof Error ? reason.message : 'Invalid amount')
              return
            }
            saveTransfer.mutate()
          }}
        >
          <label className="text-sm">
            From account
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={fromAccount} onChange={(event) => setFromAccount(event.target.value)} required disabled={editingTransferGroupId !== null}>
              <option value="">Select</option>
              {accounts.data?.accounts.filter((account) => account.is_active || account.id === fromAccount).map((account) => (
                <option key={account.id} value={account.id}>{account.name}</option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            To account
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={toAccount} onChange={(event) => setToAccount(event.target.value)} required disabled={editingTransferGroupId !== null}>
              <option value="">Select</option>
              {accounts.data?.accounts.filter((account) => account.is_active || account.id === toAccount).map((account) => (
                <option key={account.id} value={account.id}>{account.name}</option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            Date
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" type="date" value={transferDate} onChange={(event) => setTransferDate(event.target.value)} required />
          </label>
          <label className="text-sm">
            Amount (HK$)
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={transferAmount} onChange={(event) => setTransferAmount(event.target.value)} required />
          </label>
          <label className="text-sm md:col-span-3">
            Description
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={transferDescription} onChange={(event) => setTransferDescription(event.target.value)} required />
          </label>
          <div className="flex items-end gap-2">
            <button className="rounded border border-teal px-4 py-2 text-sm font-semibold text-teal disabled:opacity-60" type="submit" disabled={saveTransfer.isPending}>
              {saveTransfer.isPending ? 'Saving...' : editingTransferGroupId ? 'Update transfer' : 'Add transfer'}
            </button>
            {editingTransferGroupId ? (
              <button className="rounded border border-slate-300 px-4 py-2 text-sm" type="button" onClick={resetTransferForm}>
                Cancel
              </button>
            ) : null}
          </div>
        </form>
      </section>

      {pendingDelete ? (
        <ConfirmDialog
          title="Delete transaction"
          message={pendingDelete.kind === 'transfer' ? 'Delete both legs of this transfer?' : 'Delete this transaction?'}
          confirmLabel="Delete"
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => {
            const transaction = pendingDelete
            setPendingDelete(null)
            removeTransaction.mutate(transaction)
          }}
        />
      ) : null}
      {message ? <p className="text-sm text-teal">{message}</p> : null}
      {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <div className="grid gap-3 md:grid-cols-3">
          <label className="text-sm">
            Search
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={search} onChange={(event) => { setSearch(event.target.value); setPage(1) }} />
          </label>
          <label className="text-sm">
            Account filter
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={accountId} onChange={(event) => { setAccountId(event.target.value); setPage(1) }}>
              <option value="">All accounts</option>
              {accounts.data?.accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
            </select>
          </label>
          <label className="text-sm">
            Category filter
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={categoryFilter} onChange={(event) => setDrilldown('category_id', event.target.value)}>
              <option value="">All categories</option>
              {categories.data?.items.map((category) => (
                <option key={category.id} value={category.id}>{category.name} ({category.direction})</option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            From
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" type="date" value={startDate} onChange={(event) => setDrilldown('start_date', event.target.value)} />
          </label>
          <label className="text-sm">
            Until
            <input className="mt-1 w-full rounded border border-slate-300 px-3 py-2" type="date" value={endDate} onChange={(event) => setDrilldown('end_date', event.target.value)} />
          </label>
          <label className="text-sm">
            Kind filter
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={kindFilter} onChange={(event) => { setKindFilter(event.target.value); setPage(1) }}>
              <option value="">All kinds</option>
              <option value="income">Income</option>
              <option value="expense">Expense</option>
              <option value="refund">Refund</option>
              <option value="transfer">Transfer</option>
            </select>
          </label>
        </div>
        {transactions.isPending ? <p className="mt-4">Loading transactions...</p> : null}
        {transactions.isError ? <p className="mt-4 text-danger" role="alert">Transactions could not be loaded.</p> : null}
        {transactions.data && transactions.data.total === 0 ? <p className="mt-4 text-sm text-slate-600">No transactions yet.</p> : null}
        {transactions.data && transactions.data.items.length > 0 ? (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-slate-500">
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2 pr-3">Account</th>
                  <th className="py-2 pr-3">Description</th>
                  <th className="py-2 pr-3">Kind</th>
                  <th className="py-2 pr-3">Amount</th>
                  <th className="py-2">Actions</th>
                </tr>
              </thead>
              <tbody>
                {transactions.data.items.map((transaction) => (
                  <tr key={transaction.id} className="border-b border-slate-100">
                    <td className="py-2 pr-3">{transaction.transacted_on}</td>
                    <td className="py-2 pr-3">{accountName.get(transaction.account_id) ?? transaction.account_id}</td>
                    <td className="py-2 pr-3">{transaction.description}</td>
                    <td className="py-2 pr-3">{transaction.kind}</td>
                    <td className="py-2 pr-3">{formatHkd(transaction.amount_cents)}</td>
                    <td className="py-2">
                      {transaction.kind === 'transfer' && transaction.transfer_group_id ? (
                        <button
                          className="mr-2 underline"
                          type="button"
                          onClick={() => {
                            void beginTransferEdit(transaction.transfer_group_id ?? '')
                          }}
                        >
                          Edit transfer
                        </button>
                      ) : (
                        <button
                          className="mr-2 underline"
                          type="button"
                          onClick={() => {
                            if (transaction.kind === 'income' || transaction.kind === 'expense' || transaction.kind === 'refund') {
                              setKind(transaction.kind)
                            }
                            setEditingTransferGroupId(null)
                            setEditingId(transaction.id)
                            setTxAccount(transaction.account_id)
                            setDate(transaction.transacted_on)
                            setAmount(centsToDecimal(transaction.amount_cents))
                            setDescription(transaction.description)
                            setMerchant(transaction.merchant ?? '')
                            setCategoryId(transaction.category_id ?? '')
                            setOriginalId(transaction.original_transaction_id ?? '')
                          }}
                        >
                          Edit
                        </button>
                      )}
                      <button
                        className="text-danger underline"
                        type="button"
                        onClick={() => setPendingDelete(transaction)}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-3 flex items-center gap-3 text-sm">
              <button className="rounded border px-3 py-1 disabled:opacity-50" type="button" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>Previous</button>
              <span>Page {transactions.data.page} of {Math.max(1, Math.ceil(transactions.data.total / transactions.data.page_size))}</span>
              <button className="rounded border px-3 py-1 disabled:opacity-50" type="button" disabled={page * transactions.data.page_size >= transactions.data.total} onClick={() => setPage((current) => current + 1)}>Next</button>
            </div>
          </div>
        ) : null}
      </section>
    </div>
  )
}
