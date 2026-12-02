import { expect, test } from '@playwright/test'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

import { startStack, type Stack } from './server.ts'

test('csv import previews before commit and then posts the row', async ({ page }) => {
  let stack: Stack | undefined
  try {
    stack = await startStack({ provider: 'browser' })
    const account = await page.request.post(`${stack.api}/api/v1/accounts`, {
      data: {
        name: 'Import Bank',
        type: 'bank',
        opening_balance_cents: 0,
        opening_balance_date: '2026-07-31',
      },
    })
    expect(account.ok()).toBe(true)
    const file = path.join(mkdtempSync(path.join(tmpdir(), 'finpilot-csv-')), 'import.csv')
    writeFileSync(
      file,
      'date,description,merchant,amount,external_id,kind,refund_reference\n2026-11-02,E2E Cafe,Cafe,-12.50,E2E1,expense,\n',
    )
    await page.goto(`${stack.web}/transactions`)
    await page.getByRole('button', { name: 'Import CSV' }).click()
    const wizard = page.locator('form').filter({ has: page.getByRole('button', { name: 'Inspect headers' }) })
    await wizard.getByLabel('Account').selectOption({ label: 'Import Bank' })
    await wizard.locator('input[type="file"]').setInputFiles(file)
    await wizard.getByRole('button', { name: 'Inspect headers' }).click()
    await page.getByRole('button', { name: 'Preview rows' }).click()
    await expect(page.getByText('E2E Cafe')).toBeVisible()
    const before = await page.request.get(`${stack.api}/api/v1/transactions?page=1&page_size=1`)
    expect((await before.json()).total).toBe(0)
    await page.getByRole('button', { name: 'Commit import' }).click()
    await expect(page.getByText('Inserted 1, excluded 0, invalid 0. Total 1.')).toBeVisible()
    await expect(page.getByText('E2E Cafe')).toBeVisible()
  } finally {
    await stack?.stop()
  }
})
