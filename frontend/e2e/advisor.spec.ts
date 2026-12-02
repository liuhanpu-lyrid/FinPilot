import { expect, test, type Page } from '@playwright/test'

import { seedRichLedger, startStack, type Stack } from './server.ts'

let stack: Stack

test.describe.configure({ mode: 'serial' })

test.beforeAll(async () => {
  stack = await startStack({ provider: 'browser' })
  await seedRichLedger(stack.api)
})

test.afterAll(async () => {
  await stack.stop()
})

test('advisor conversation, evidence, trace, reload, and loading state', async ({ page }) => {
  await page.goto(`${stack.web}/advisor`)
  await expect(page.getByRole('heading', { name: 'AI Advisor' })).toBeVisible()
  await page.getByRole('button', { name: 'New' }).click()
  await expect(page.getByRole('button', { name: 'New conversation' })).toBeVisible()

  await page.getByRole('button', { name: 'What was my signed net expense last month?' }).click()
  await expect(page.locator('#advisor-message')).toHaveValue('What was my signed net expense last month?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(latestAssistant(page).getByTestId('evidence-amount').filter({ hasText: 'HK$1,200.00' })).toBeVisible()
  await expect(page.locator('#advisor-message')).toHaveValue('')
  await page.getByRole('button', { name: 'Tool trace' }).last().click()
  await expect(page.getByText('get_financial_snapshot')).toBeVisible()

  await ask(page, 'What is my current tracked balance?', 'HK$30,100.00')
  await ask(page, 'What is the Cash account balance?', 'HK$500.00')
  await expect(page.getByText('This answer was replaced with the tool results.')).toHaveCount(0)

  await page.reload()
  await expect(page.getByText('HK$30,100.00').first()).toBeVisible()

  const box = page.locator('#advisor-message')
  await expect(box).toBeEnabled()
  await box.fill('SLOWCHECK what is my tracked balance?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.getByText('Analyzing your finances...')).toBeVisible()
  await expect(page.getByText('Analyzing your finances...')).toBeHidden()
})

function latestAssistant(page: Page) {
  return page.locator('article').filter({ hasText: 'ASSISTANT' }).last()
}

async function ask(page: Page, text: string, evidence: string): Promise<void> {
  const box = page.locator('#advisor-message')
  await expect(box).toBeEnabled()
  await expect(box).toHaveValue('')
  await box.fill(text)
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(latestAssistant(page).getByTestId('evidence-amount').filter({ hasText: evidence })).toBeVisible()
  await expect(page.getByText('Analyzing your finances...')).toHaveCount(0)
  await expect(box).toHaveValue('')
}

test('advisor remains usable on a mobile viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(`${stack.web}/advisor`)
  await expect(page.locator('#advisor-message')).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
  expect(overflow).toBe(false)
})
