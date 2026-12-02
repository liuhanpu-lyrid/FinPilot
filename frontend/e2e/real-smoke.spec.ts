import { readFileSync } from 'node:fs'
import path from 'node:path'

import { expect, test } from '@playwright/test'

import { seedRichLedger, startStack } from './server.ts'

function configuredKey(): string {
  const file = path.resolve(import.meta.dirname, '../../.env')
  const line = readFileSync(file, 'utf8')
    .split('\n')
    .find((item) => item.startsWith('FINPILOT_LLM_API_KEY='))
  return (line ?? '').slice('FINPILOT_LLM_API_KEY='.length).trim()
}

async function stamp(api: string): Promise<string> {
  const routes = ['/api/v1/accounts', '/api/v1/transactions?page=1&page_size=100', '/api/v1/goals']
  const bodies = []
  for (const route of routes) {
    const response = await fetch(`${api}${route}`)
    if (!response.ok) {
      throw new Error(`stamp ${route} ${response.status}`)
    }
    bodies.push(await response.json())
  }
  return JSON.stringify(bodies)
}

test('real provider answers one balance question on an isolated ledger', async ({ page }) => {
  test.skip(process.env.FINPILOT_E2E_REAL !== '1', 'Set FINPILOT_E2E_REAL=1 to spend a real model request.')
  test.setTimeout(90_000)
  const secret = configuredKey()
  expect(secret.length).toBeGreaterThan(8)
  const stack = await startStack({ provider: 'deepseek' })
  try {
    await seedRichLedger(stack.api)
    const before = await stamp(stack.api)
    await page.goto(`${stack.web}/advisor`)
    const chatResponse = page.waitForResponse(
      (response) => response.url().includes('/api/v1/agent/chat') && response.request().method() === 'POST',
    )
    await page.locator('#advisor-message').fill('What is my current tracked balance?')
    await page.getByRole('button', { name: 'Send' }).click()
    const response = await chatResponse
    const raw = await response.text()
    expect(raw.includes(secret)).toBe(false)
    const body = JSON.parse(raw) as {
      reply?: string
      used_tools?: string[]
      evidence?: Array<{ amount_cents: number | null }>
      trace_id?: string
      model_reply?: string | null
      code?: string
    }
    expect(response.ok(), `chat ${response.status()} ${body.code ?? ''}`).toBe(true)
    expect(body.reply).toContain('HK$30,100.00')
    expect(body.used_tools?.length).toBeGreaterThan(0)
    expect(body.evidence?.some((item) => item.amount_cents === 3_010_000)).toBe(true)
    expect((body.model_reply ?? '').includes(secret)).toBe(false)
    expect(body.reply?.includes(secret)).toBe(false)
    const traceResponse = await fetch(`${stack.api}/api/v1/agent/traces/${body.trace_id}`)
    expect(traceResponse.ok).toBe(true)
    const trace = (await traceResponse.json()) as {
      provider: string
      model: string
      tool_call_count: number
      billed_cost_usd: string | null
    }
    expect(trace.provider).toBe('deepseek')
    expect(trace.model).not.toBe('browser-fixture')
    expect(trace.tool_call_count).toBeGreaterThan(0)
    expect(trace.billed_cost_usd ?? null).toBeNull()
    expect(JSON.stringify(trace).includes(secret)).toBe(false)
    await expect(page.getByTestId('evidence-amount').filter({ hasText: 'HK$30,100.00' })).toBeVisible()
    const traceButton = page.getByRole('button', { name: 'Tool trace' })
    await traceButton.click()
    await expect(traceButton).toHaveAttribute('aria-expanded', 'true')
    await expect(page.getByText(body.used_tools?.[0] ?? 'missing-tool')).toBeVisible()
    expect(await stamp(stack.api)).toBe(before)
    expect((await page.content()).includes(secret)).toBe(false)
  } finally {
    await stack.stop()
  }
})
