import { type ChildProcess, spawn } from 'node:child_process'
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import path from 'node:path'

const ROOT = path.resolve(import.meta.dirname, '../..')
const BACKEND = path.join(ROOT, 'backend')
const FRONTEND = path.join(ROOT, 'frontend')
const PYTHON = path.join(ROOT, 'venv/bin/python')
const VITE = path.join(FRONTEND, 'node_modules/.bin/vite')

export type StackOptions = {
  provider: 'browser' | 'stub' | 'deepseek'
  apiKey?: string
}

export type Stack = {
  api: string
  web: string
  database: string
  stop: () => Promise<void>
  restart: (options: StackOptions) => Promise<void>
}

export async function startStack(options: StackOptions): Promise<Stack> {
  const directory = mkdtempSync(path.join(tmpdir(), 'finpilot-e2e-'))
  const database = path.join(directory, 'test.db')
  const apiPort = await freePort()
  const webPort = await freePort()
  const apiUrl = `http://127.0.0.1:${apiPort}`
  const webUrl = `http://127.0.0.1:${webPort}`
  let api: ChildProcess | undefined
  let web: ChildProcess | undefined

  function environment(next: StackOptions): NodeJS.ProcessEnv {
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      FINPILOT_DATABASE_URL: `sqlite:///${database}`,
      FINPILOT_ENV: 'test',
      FINPILOT_FIXED_TODAY: '2026-12-02',
      FINPILOT_LLM_PROVIDER: next.provider,
      FINPILOT_LLM_MODEL: 'deepseek-flash',
      FINPILOT_LLM_THINKING: 'disabled',
      FINPILOT_LLM_MAX_RETRIES: '0',
      FINPILOT_CORS_ORIGINS: `http://127.0.0.1:${webPort}`,
      FINPILOT_ALLOWED_HOSTS: 'localhost,127.0.0.1,testserver',
    }
    if (next.apiKey !== undefined) {
      env.FINPILOT_LLM_API_KEY = next.apiKey
    }
    return env
  }

  async function boot(next: StackOptions): Promise<void> {
    const env = environment(next)
    api = spawn(PYTHON, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(apiPort)], {
      cwd: BACKEND,
      env,
      detached: true,
      stdio: 'ignore',
    })
    web = spawn(VITE, ['--host', '127.0.0.1', '--port', String(webPort), '--strictPort', '--bypass-lock'], {
      cwd: FRONTEND,
      env: { ...env, VITE_API_BASE_URL: apiUrl },
      detached: true,
      stdio: 'ignore',
    })
    record(api.pid)
    record(web.pid)
    try {
      await waitFor(`${apiUrl}/health`)
      await waitFor(webUrl)
    } catch (error) {
      await halt()
      throw error
    }
  }

  async function halt(): Promise<void> {
    await stop(api)
    await stop(web)
    api = undefined
    web = undefined
    await waitUntilDown(`${apiUrl}/health`)
    await waitUntilDown(webUrl)
  }

  await run(PYTHON, ['-m', 'alembic', 'upgrade', 'head'], BACKEND, environment(options))
  await boot(options)
  return {
    api: apiUrl,
    web: webUrl,
    database,
    restart: async (next) => {
      await halt()
      await boot(next)
    },
    stop: async () => {
      await halt()
      rmSync(directory, { recursive: true, force: true })
    },
  }
}

export async function seedRichLedger(api: string): Promise<void> {
  const bank = await send(api, 'POST', '/api/v1/accounts', {
    name: 'Bank',
    type: 'bank',
    opening_balance_cents: 0,
    opening_balance_date: '2026-07-31',
  })
  const cash = await send(api, 'POST', '/api/v1/accounts', {
    name: 'Cash',
    type: 'cash',
    opening_balance_cents: 0,
    opening_balance_date: '2026-07-31',
  })
  const bankId = String(bank.id)
  const cashId = String(cash.id)
  await transaction(api, bankId, '2026-09-01', 'income', 1_000_000, 'September salary', 'cat-income-salary')
  await transaction(api, bankId, '2026-09-02', 'expense', -200_000, 'September dining', 'cat-expense-dining', 'Cafe')
  await transaction(api, bankId, '2026-10-01', 'income', 1_000_000, 'October salary', 'cat-income-salary')
  const october = await transaction(api, bankId, '2026-10-05', 'expense', -100_000, 'October dining', 'cat-expense-dining', 'Cafe')
  await transaction(api, bankId, '2026-10-15', 'expense', -50_000, 'October groceries', 'cat-expense-groceries', 'Wellcome')
  await transaction(api, bankId, '2026-11-01', 'income', 1_500_000, 'November salary', 'cat-income-salary')
  await transaction(api, bankId, '2026-11-03', 'expense', -180_000, 'November dining', 'cat-expense-dining', 'Campus Cafe')
  await send(api, 'POST', '/api/v1/transactions', {
    account_id: bankId,
    transacted_on: '2026-11-10',
    kind: 'refund',
    amount_cents: 100_000,
    description: 'October dining refund',
    merchant: 'Campus Cafe',
    original_transaction_id: october.id,
  })
  await transaction(api, bankId, '2026-11-12', 'expense', -40_000, 'November show', 'cat-expense-entertainment', 'Netflix')
  await transaction(api, bankId, '2026-12-01', 'expense', -20_000, 'December dining', 'cat-expense-dining', 'Cafe')
  await send(api, 'POST', '/api/v1/transfers', {
    from_account_id: bankId,
    to_account_id: cashId,
    transacted_on: '2026-11-20',
    amount_cents: 50_000,
    description: 'Move cash',
  })
}

function record(pid: number | undefined): void {
  const directory = process.env.FINPILOT_TEST_PID_DIR
  if (!directory || pid === undefined) {
    return
  }
  writeFileSync(path.join(directory, `${pid}.pid`), String(pid))
}

async function transaction(
  api: string,
  accountId: string,
  transactedOn: string,
  kind: string,
  amountCents: number,
  description: string,
  categoryId: string,
  merchant?: string,
): Promise<{ id: string }> {
  return send(api, 'POST', '/api/v1/transactions', {
    account_id: accountId,
    transacted_on: transactedOn,
    kind,
    amount_cents: amountCents,
    description,
    category_id: categoryId,
    merchant,
  })
}

async function send(api: string, method: string, route: string, body: unknown): Promise<{ id: string }> {
  const response = await fetch(`${api}${route}`, {
    method,
    headers: { 'content-type': 'application/json', accept: 'application/json' },
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new Error(`${method} ${route} ${response.status} ${await response.text()}`)
  }
  return response.json() as Promise<{ id: string }>
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.listen(0, '127.0.0.1', () => {
      const address = server.address()
      if (address === null || typeof address === 'string') {
        reject(new Error('no port'))
        return
      }
      const { port } = address
      server.close(() => resolve(port))
    })
  })
}

function run(command: string, args: string[], cwd: string, env: NodeJS.ProcessEnv): Promise<void> {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, { cwd, env })
    let output = ''
    child.stdout?.on('data', (chunk: Buffer) => {
      output += chunk.toString()
    })
    child.stderr?.on('data', (chunk: Buffer) => {
      output += chunk.toString()
    })
    child.on('exit', (code) => {
      if (code === 0) {
        resolve()
      } else {
        reject(new Error(output.slice(-500)))
      }
    })
  })
}

async function waitFor(url: string): Promise<void> {
  const deadline = Date.now() + 20_000
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url)
      if (response.ok || response.status === 404) {
        return
      }
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 200))
    }
  }
  throw new Error(`timed out waiting for ${url}`)
}

async function waitUntilDown(url: string): Promise<void> {
  const deadline = Date.now() + 10_000
  while (Date.now() < deadline) {
    try {
      await fetch(url)
      await new Promise((resolve) => setTimeout(resolve, 100))
    } catch {
      return
    }
  }
}

async function stop(child: ChildProcess | undefined): Promise<void> {
  if (child?.pid === undefined || child.killed) {
    return
  }
  try {
    process.kill(-child.pid, 'SIGTERM')
  } catch {
    child.kill('SIGTERM')
  }
}
