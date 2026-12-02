import { expect, test } from '@playwright/test'

import { seedRichLedger, startStack } from './server.ts'

test('real provider answers one balance question on an isolated ledger', async ({ page }) => {
  test.skip(process.env.FINPILOT_E2E_REAL !== '1', 'Set FINPILOT_E2E_REAL=1 to spend a real model request.')
  const stack = await startStack({ provider: 'deepseek' })
  try {
    await seedRichLedger(stack.api)
    await page.goto(`${stack.web}/advisor`)
    await page.locator('#advisor-message').fill('What is my current tracked balance?')
    await page.getByRole('button', { name: 'Send' }).click()
    await expect(page.getByTestId('evidence-amount').filter({ hasText: 'HK$30,100.00' })).toBeVisible({ timeout: 60_000 })
  } finally {
    await stack.stop()
  }
})
