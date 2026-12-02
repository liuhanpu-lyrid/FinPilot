import { expect, test, type Page } from '@playwright/test'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

import { startStack, type Stack } from './server.ts'

test('E2E-01 import, plan, chat, edit, restart, and no-key finance', async ({ page }) => {
  test.setTimeout(180_000)
  let stack: Stack | undefined
  try {
    stack = await startStack({ provider: 'browser' })
    await createAccount(stack, 'Workflow Bank')
    await createAccount(stack, 'Workflow Cash')
    await importExpense(page, stack)

    await page.goto(`${stack.web}/`)
    await page.getByLabel('Month').fill('2026-11')
    await expect(metric(page, 'Gross expense')).toContainText('HK$12.50')
    await expect(metric(page, 'Signed net expense')).toContainText('HK$12.50')
    await expect(metric(page, 'Surplus')).toContainText('-HK$12.50')
    await expect(metric(page, 'Current balance as of 2026-12-02')).toContainText('-HK$12.50')

    await page.goto(`${stack.web}/budgets`)
    await budgetMonth(page).fill('2026-11')
    const budgetForm = page.locator('form').filter({ has: page.getByRole('button', { name: 'Save budget' }) })
    await budgetForm.getByLabel('Expense category').selectOption({ label: 'Dining' })
    await budgetForm.getByLabel('Limit (HK$)').fill('100.00')
    await budgetForm.getByRole('button', { name: 'Save budget' }).click()
    await expect(page.getByText('Spent HK$12.50 of HK$100.00')).toBeVisible()

    await page.getByRole('button', { name: 'New goal' }).click()
    const goalForm = page.locator('form').filter({ has: page.getByRole('heading', { name: 'New savings goal' }) })
    await goalForm.getByLabel('Name').fill('Workflow reserve')
    await goalForm.getByLabel('Target (HK$)').fill('6000')
    await goalForm.getByRole('button', { name: 'Save goal' }).click()
    await expect(page.getByText('Workflow reserve')).toBeVisible()
    await expect(page.getByText('Required per month').locator('xpath=..')).toContainText('HK$1,000.00')

    await page.goto(`${stack.web}/advisor`)
    await page.locator('#advisor-message').fill('What is my current tracked balance?')
    await page.getByRole('button', { name: 'Send' }).click()
    await expect(page.getByTestId('evidence-amount').filter({ hasText: '-HK$12.50' }).first()).toBeVisible()

    await page.goto(`${stack.web}/transactions`)
    const expenseRow = page.getByRole('row', { name: /Workflow Cafe/ })
    await expenseRow.getByRole('button', { name: 'Edit', exact: true }).click()
    const transactionForm = page.locator('form').filter({ has: page.getByRole('button', { name: 'Update transaction' }) })
    await transactionForm.getByLabel('Amount (HK$)').fill('20.00')
    await transactionForm.getByRole('button', { name: 'Update transaction' }).click()
    await expect(page.getByText('Transaction updated.')).toBeVisible()

    await page.goto(`${stack.web}/`)
    await page.getByLabel('Month').fill('2026-11')
    await expect(metric(page, 'Gross expense')).toContainText('HK$20.00')
    await expect(metric(page, 'Current balance as of 2026-12-02')).toContainText('-HK$20.00')

    await page.goto(`${stack.web}/budgets`)
    await budgetMonth(page).fill('2026-11')
    await expect(page.getByText('Spent HK$20.00 of HK$100.00')).toBeVisible()

    await page.goto(`${stack.web}/transactions`)
    const transferForm = page.locator('form').filter({ has: page.getByRole('button', { name: 'Add transfer' }) })
    await transferForm.getByLabel('From account').selectOption({ label: 'Workflow Bank' })
    await transferForm.getByLabel('To account').selectOption({ label: 'Workflow Cash' })
    await transferForm.getByLabel('Date').fill('2026-11-20')
    await transferForm.getByLabel('Amount (HK$)').fill('10.00')
    await transferForm.getByLabel('Description').fill('Move cash')
    await transferForm.getByRole('button', { name: 'Add transfer' }).click()
    await expect(page.getByText('Transfer saved to both accounts.')).toBeVisible()

    await page.getByRole('row', { name: /Move cash/ }).first().getByRole('button', { name: 'Edit transfer' }).click()
    const transferEdit = page.locator('form').filter({ has: page.getByRole('button', { name: 'Update transfer' }) })
    await expect(transferEdit.getByLabel('From account')).toBeDisabled()
    await expect(transferEdit.getByLabel('To account')).toBeDisabled()
    await transferEdit.getByLabel('Amount (HK$)').fill('15.00')
    await transferEdit.getByRole('button', { name: 'Update transfer' }).click()
    await expect(page.getByText('Transfer updated on both accounts.')).toBeVisible()
    const transfers = await page.request.get(`${stack.api}/api/v1/transactions?kind=transfer&page_size=20`)
    expect(transfers.ok()).toBe(true)
    const amounts = ((await transfers.json()) as { items: { amount_cents: number }[] }).items.map((item) => item.amount_cents)
    expect(amounts.sort((left, right) => left - right)).toEqual([-1500, 1500])

    await stack.restart({ provider: 'browser' })
    await page.goto(`${stack.web}/`)
    await page.getByLabel('Month').fill('2026-11')
    await expect(metric(page, 'Gross expense')).toContainText('HK$20.00')
    await expect(metric(page, 'Current balance as of 2026-12-02')).toContainText('-HK$20.00')
    await expect(page.getByText('Workflow reserve')).toBeVisible()

    await stack.restart({ provider: 'deepseek', apiKey: '' })
    await page.goto(`${stack.web}/advisor`)
    await expect(page.getByText('The model API key is not configured')).toBeVisible()
    await expect(page.locator('#advisor-message')).toBeDisabled()
    const overview = await page.request.get(`${stack.api}/api/v1/dashboard/overview?month=2026-11`)
    expect(overview.ok()).toBe(true)
    const body = (await overview.json()) as { gross_expense_cents: number; tracked_balance_cents: number }
    expect(body.gross_expense_cents).toBe(2000)
    expect(body.tracked_balance_cents).toBe(-2000)
  } finally {
    await stack?.stop()
  }
})

test('settings can create a custom category', async ({ page }) => {
  let stack: Stack | undefined
  try {
    stack = await startStack({ provider: 'browser' })
    await page.goto(`${stack.web}/settings`)
    const categories = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Categories' }) })
    await categories.getByLabel('Name').fill('Course books')
    await categories.getByLabel('Direction').selectOption('expense')
    await categories.getByRole('button', { name: 'Add category' }).click()
    await expect(categories.getByText('Course books · expense')).toBeVisible()
    await page.goto(`${stack.web}/transactions`)
    await expect(page.getByRole('combobox', { name: 'Category', exact: true })).toContainText('Course books')
  } finally {
    await stack?.stop()
  }
})

function metric(page: Page, label: string) {
  return page.getByText(label, { exact: true }).locator('xpath=..')
}

function budgetMonth(page: Page) {
  return page
    .locator('section')
    .filter({ has: page.getByRole('heading', { name: 'Budgets', exact: true }) })
    .getByRole('textbox', { name: 'Month', exact: true })
}

async function createAccount(stack: Stack, name: string): Promise<void> {
  const response = await fetch(`${stack.api}/api/v1/accounts`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', accept: 'application/json' },
    body: JSON.stringify({
      name,
      type: 'bank',
      opening_balance_cents: 0,
      opening_balance_date: '2026-07-31',
    }),
  })
  if (!response.ok) {
    throw new Error(await response.text())
  }
}

async function importExpense(page: Page, stack: Stack): Promise<void> {
  const file = path.join(mkdtempSync(path.join(tmpdir(), 'finpilot-e2e-')), 'workflow.csv')
  writeFileSync(
    file,
    'date,description,merchant,amount,external_id,kind\n2026-11-02,Workflow Cafe,Cafe,-12.50,WF1,expense\n',
  )
  await page.goto(`${stack.web}/transactions`)
  await page.getByRole('button', { name: 'Import CSV' }).click()
  const wizard = page.locator('form').filter({ has: page.getByRole('button', { name: 'Inspect headers' }) })
  await wizard.getByLabel('Account').selectOption({ label: 'Workflow Bank' })
  await wizard.locator('input[type="file"]').setInputFiles(file)
  await wizard.getByRole('button', { name: 'Inspect headers' }).click()
  await page.getByRole('button', { name: 'Preview rows' }).click()
  await expect(page.getByText('Workflow Cafe')).toBeVisible()
  await page.locator('table').locator('select').selectOption({ label: 'Dining (expense)' })
  const before = await page.request.get(`${stack.api}/api/v1/transactions?page=1&page_size=1`)
  expect(((await before.json()) as { total: number }).total).toBe(0)
  await page.getByRole('button', { name: 'Commit import' }).click()
  await expect(page.getByText('Inserted 1, excluded 0, invalid 0. Total 1.')).toBeVisible()
}
