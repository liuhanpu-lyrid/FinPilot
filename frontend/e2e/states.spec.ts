import { expect, test } from '@playwright/test'

import { startStack, type Stack } from './server.ts'

test('provider error does not claim that tool results were used', async ({ page }) => {
  let stack: Stack | undefined
  try {
    stack = await startStack({ provider: 'stub' })
    await page.goto(`${stack.web}/advisor`)
    await page.locator('#advisor-message').fill('What is my current tracked balance?')
    await page.getByRole('button', { name: 'Send' }).click()
    await expect(page.getByRole('alert')).toContainText('The financial model could not be reached')
    await expect(page.getByText('This answer was replaced with the tool results.')).toHaveCount(0)
    await expect(page.getByText('tool results')).toHaveCount(0)
  } finally {
    await stack?.stop()
  }
})

test('missing credentials keep finance available and disable chat', async ({ page }) => {
  let stack: Stack | undefined
  try {
    stack = await startStack({ provider: 'deepseek', apiKey: '' })
    await page.goto(`${stack.web}/advisor`)
    await expect(page.getByText('The model API key is not configured')).toBeVisible()
    await expect(page.locator('#advisor-message')).toBeDisabled()
    const health = await page.request.get(`${stack.api}/api/v1/dashboard/overview`)
    expect(health.ok()).toBe(true)
  } finally {
    await stack?.stop()
  }
})
