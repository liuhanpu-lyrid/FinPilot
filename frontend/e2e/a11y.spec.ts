import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

import { startStack, type Stack } from './server.ts'

const ROUTES = ['/', '/transactions', '/budgets', '/advisor', '/settings']

for (const width of [1280, 390]) {
  test(`main pages stay usable at ${width}px`, async ({ page }) => {
    test.setTimeout(120_000)
    let stack: Stack | undefined
    try {
      stack = await startStack({ provider: 'browser' })
      await page.setViewportSize({ width, height: 844 })
      for (const route of ROUTES) {
        await page.goto(`${stack.web}${route}`)
        await expect(page.getByRole('navigation', { name: 'Primary' })).toBeVisible()
        const results = await new AxeBuilder({ page }).analyze()
        const blocking = results.violations.filter((item) => item.impact === 'serious' || item.impact === 'critical')
        expect(blocking, JSON.stringify(blocking.map((item) => item.id))).toEqual([])
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1)
        expect(overflow).toBe(false)
      }
    } finally {
      await stack?.stop()
    }
  })
}
