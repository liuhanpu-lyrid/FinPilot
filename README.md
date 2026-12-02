<p align="center">
  <img src="docs/assets/logo.svg" alt="FinPilot AI logo" width="72" height="72">
</p>

<h1 align="center">FinPilot AI</h1>

<p align="center">An Evidence-Grounded Personal Finance Management Agent</p>

<p align="center"><strong>Understand your finances. Plan your future. Trust the numbers.</strong></p>

<p align="center">
  <a href="https://github.com/liuhanpu-lyrid/FinPilot/releases/tag/v1.0.0"><img alt="Release v1.0.0" src="https://img.shields.io/badge/release-v1.0.0-0f766e"></a>
  <a href="https://github.com/liuhanpu-lyrid/FinPilot/actions/workflows/ci.yml"><img alt="GitHub Actions CI" src="https://github.com/liuhanpu-lyrid/FinPilot/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-0f2744">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688">
  <img alt="React" src="https://img.shields.io/badge/React-149ECA">
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6">
  <img alt="SQLite" src="https://img.shields.io/badge/SQLite-003B57">
</p>

<p align="center">
  <a href="#overview">Overview</a> ·
  <a href="#product-showcase">Product</a> ·
  <a href="#key-features">Features</a> ·
  <a href="#system-architecture">Architecture</a> ·
  <a href="#ai-agent-workflow">Agent</a> ·
  <a href="#experimental-evaluation">Evaluation</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#documentation">Docs</a>
</p>

FinPilot AI is a local personal-finance application for Hong Kong students and early-career users. It imports HKD transactions, calculates budgets, savings, and cash-flow forecasts in deterministic Python, and lets a tool-calling model explain those results. Financial amounts shown by the advisor come from the same services as the dashboard. When the model text does not match that evidence, the application replaces it with a deterministic summary.

Release `v1.0.0` is commit [`274d6271f1ddb13768d0f66c510034c2581962c5`](https://github.com/liuhanpu-lyrid/FinPilot/commit/274d6271f1ddb13768d0f66c510034c2581962c5). That tag is immutable. The interface is English. Business dates use `Asia/Hong_Kong`. The currency is HKD only.

## Overview

A general chat model can sound confident about a balance it has never seen. FinPilot separates the two jobs. The ledger, import pipeline, dashboard, budgets, goals, simulator, and forecast are ordinary application code. The model selects read-only tools and writes an explanation. It does not receive a database session, and it does not calculate the authoritative totals.

The product is a single-user application bound to `127.0.0.1`. It is suitable for a local ledger and a reproducible course demonstration. It does not connect to a bank, place trades, convert currencies, authenticate multiple users, or deploy as a public service.

Without a model key, every financial page still works. The advisor input is disabled and `POST /api/v1/agent/chat` returns 503.

## Product Showcase

The screenshots below come from the running application. Playwright drove an isolated temporary database, loaded the synthetic demo seed, and added two November 2026 budgets plus one savings goal. The fixed business date for this capture is 2026-12-02. The local `backend/data/finpilot.db` file was not opened for writing. The advisor frames use the deterministic browser fixture, not a paid model call.

These images were added on `main` after the immutable `v1.0.0` software tag. Checking out that tag reproduces the released application and does not include this showcase.

The demo ledger spends more than it receives, largely on housing and education, so the tracked balance is negative. That balance is the API result for this synthetic ledger.

![Dashboard for November 2026, with category spending and a six-month trend](docs/assets/dashboard-desktop.png)

![November budgets, including an 80 percent housing warning, and shared savings capacity](docs/assets/budgets-desktop.png)

![Advisor evidence cards for last month's signed net expense. The reply text is the browser fixture, and the amounts come from the financial services.](docs/assets/advisor-evidence-desktop.png)

![Dashboard at a 390 by 844 viewport](docs/assets/dashboard-mobile.png)

Additional captures from the same ledger:

- [Transaction ledger](docs/assets/transactions-desktop.png)
- [CSV preview with invalid rows, a duplicate external ID, and a suspected transfer](docs/assets/import-wizard-desktop.png)
- [Savings goal and historical-mean forecast](docs/assets/savings-goals-desktop.png)
- [What-if simulator result](docs/assets/savings-simulator-desktop.png)
- [Expanded tool trace for the fixture](docs/assets/advisor-trace-desktop.png)
- [Account baseline and categories](docs/assets/settings-desktop.png). The capture server used the test-only browser provider, so a model-status row in that session is not a production key.

The advisor fixture identifies itself as `browser-fixture`. Its reply lists evidence labels directly. The evidence cards and tool trace are still produced by the read-only financial tools. A production response from DeepSeek is not shown here.

## Key Features

FinPilot keeps one local HKD ledger.

- **Accounts and transactions.** Opening balances, income, expenses, and filters are stored as integer cents. The dashboard separates the selected month from the current tracked balance.
- **Refunds and transfers.** A refund cannot exceed the remaining amount of its original expense. A transfer is created, edited, and deleted as one pair. The two accounts cannot be changed after creation.
- **CSV import.** Inspect headers, map columns, preview, and commit are separate steps. Preview does not post transactions. A repeated commit of the same batch returns the original summary. Strong duplicates use a non-empty external ID. Weak fingerprints warn and wait for an explicit decision.
- **Classification.** A manual category wins. Otherwise an active user merchant rule wins, then a built-in rule. If none match, the transaction stays in Uncategorized. Import classification does not call the model.
- **Budgets.** Expense categories have a monthly limit. Status uses integer-cent thresholds: warning from 80 percent, at limit at 100 percent, and over budget above that. The displayed percentage is rounded separately and does not decide the status.
- **Month completeness.** A forecast month counts only after every applicable account is explicitly confirmed. Transaction history alone does not make a month complete.
- **Savings goals.** Allocations are reservations. They do not create transactions or change account balances. Monthly need uses integer ceiling division.
- **Cash-flow forecast.** `historical_mean_v1` averages the signed surplus of up to three confirmed months inside the last three ended calendar months. With no eligible month, the numeric forecast is null.
- **What-if simulation.** A scenario can adjust income and category spending. It is not saved, and a category reduction cannot exceed that category's historical cap.
- **Read-only advisor.** Ten tools call the financial services. The production chat request accepts only a session and a message.

Suspected transfers in a CSV are excluded and then entered through the transfer form. There is no bank feed.

## System Architecture

```mermaid
flowchart LR
  UI["React UI"] --> API["FastAPI /api/v1"]
  API --> Services["Deterministic financial services"]
  Services --> DB["SQLite"]
  API --> Orchestrator["Agent orchestrator"]
  Orchestrator --> Gateway["DeepSeek-compatible gateway"]
  Orchestrator --> Tools["Read-only tool registry"]
  Tools --> Services
  Orchestrator --> Grounding["Evidence validation and fallback"]
```

The browser talks only to FastAPI. REST handlers and agent tools call the same Python services, so a dashboard total and a tool result use one implementation. Tool execution opens a short database session and rolls it back. The orchestrator does not hold that session while it waits for the model, and the model never receives a SQL connection.

The default provider is DeepSeek Chat Completions at `https://api.deepseek.com`, model `deepseek-flash`, with thinking disabled. The provider is configurable. Chat is not streamed. The model key stays in the server environment.

```mermaid
flowchart TD
  Message["User message"] --> Persist["Persist the message and open a trace"]
  Persist --> Model["Request a completion with tool schemas"]
  Model --> Decision{"Tool call still inside the limits?"}
  Decision -->|Yes| Validate["Reject unknown tools and invalid arguments"]
  Validate --> Read["Open a short read-only session"]
  Read --> Service["Call the shared financial service"]
  Service --> Close["Return evidence and roll back"]
  Close --> Model
  Decision -->|Final answer| Check["Check amounts, entity bindings, and dates"]
  Check -->|Supported| Keep["Return the grounded reply"]
  Check -->|Not supported| Fallback["Replace the reply with a deterministic summary"]
```

## AI Agent Workflow

The registered tools are:

| Tool | What it reads |
|---|---|
| `get_financial_snapshot` | Income, gross expense, refunds, signed net expense, and surplus for a half-open date range |
| `list_transactions` | At most 100 ledger rows, without using a truncated page as a total |
| `summarize_spending` | Category, month, or merchant totals |
| `get_budget_status` | Saved budgets for one month |
| `forecast_cashflow` | One to twelve months under `historical_mean_v1` |
| `simulate_savings_plan` | An unsaved scenario keyed by category ID |
| `get_saved_goal` | One goal, including its monthly requirement |
| `list_savings_goals` | Goals and their shared historical capacity |
| `list_accounts` | Account IDs and tracked balances |
| `list_categories` | Category IDs used by later tools |

One turn allows at most 4 model requests, 3 tool rounds, and 6 tool calls, including failures and the single permitted retry. The last model request asks for the final answer with tools disabled. Arguments are validated locally with Pydantic, and unexpected fields are rejected. The prompt carries the system instruction, at most 12 earlier messages, and the current message. Earlier messages are also limited to 24,000 characters. Figures from those earlier turns are not treated as fresh evidence.

After the model answers, grounding checks the reply against the current turn:

- Every HKD amount must match evidence returned by a tool.
- A goal or category name must stay paired with its own amount.
- A date in the reply must be supported by the evidence.
- A clarification that still contains an amount is replaced.
- The replacement is a deterministic summary with a `fallback_reason`. Production responses do not retain the original model text.

This catches unsupported figures in the final text. It does not eliminate hallucinations, and a grounded reply can still choose a poor explanation.

Sessions, messages, and sanitized tool traces are stored in SQLite. The trace endpoint omits the API key. The browser receives availability and evidence, not the secret.

## Technical Highlights

- Money is integer HKD cents from parsing through storage. Decimal strings are parsed exactly. Binary floating point is not used for money. Means use `ROUND_HALF_UP`, with halfway cases away from zero. Per-amount magnitude is bounded.
- Signed accounting is explicit. Net expense can be negative after refunds. Transfers stay out of income and expense and remain inside account balances.
- Budget status is an integer comparison. The two-decimal percentage is only a display value.
- Forecast eligibility is an explicit coverage record. One or two eligible months are low confidence. Three are medium confidence. Those labels describe coverage, not a probability.
- The agent and the REST API share service functions. A tool result can be reconciled with the screen that uses the same function.
- Native tool calling uses the provider's tool-call protocol. No agent framework, vector database, or retrieval index is required.
- Evaluation conditions that remove the ledger, paste the ledger into the prompt, or disable grounding exist only in the evaluation driver. `POST /api/v1/agent/chat` cannot select them.
- The default regression command does not call a paid model. GitHub Actions runs that command with an empty model key.

## Experimental Evaluation

The development benchmark and the holdout are different frozen sets. Their scores are not added together. Both are single samples of a small synthetic ledger. A numerical pass means the expected `HK$` text appears. It does not check the label beside that amount. Task completion also considers unsupported amounts, safety, and, where applicable, missing-data and multi-turn checks.

Costs below are estimated upper bounds from the published DeepSeek peak cache-miss price on 2026-12-02, with cache hits priced as misses. `billed_cost_usd` was not returned. These figures are not invoices. The saved artifacts were not rerun for this documentation.

### Development benchmark

`backend/data/agent_benchmark.json` contains 50 cases. Q23–Q25 exercise the mock tool protocol and were not sent to a model. Q22 is a local missing-key check and made no provider request. The other 46 cases were sent to `deepseek-flash`.

The reports saved by the live runs include Q22 in a denominator of 47. The later offline rescore removes Q22 and uses the revised scorer on the saved outputs. No model was called for that rescore.

| Reading | Task completion | Notes |
|---|---|---|
| Initial run, original scorer | 36 passed, 8 failed, 3 need review, of 47 | Preserved report. Includes Q22. |
| Same initial outputs, revised scorer | 44 passed, 1 failed, 1 needs review, of 46 | Real-model denominator. The failure is Q49. The review is Q20. |
| Post-fix run, revised scorer | 45 passed, 0 failed, 1 needs review, of 46 | Same revised rules, a second model sample. |

The move from 36/47 to 44/46 on the initial outputs is a scoring change: extra read-only tools became acceptable, one merchant total became acceptable, and a refusal that quoted an attack string stopped being treated as a write. It is not evidence that the model improved. Under the revised scorer, the only task-completion difference between the two samples is Q49. The first reply called the Trip target HK$20,000.00 while the evidence said HK$50,000.00. The second reply said HK$50,000.00.

Evidence fallback was 20 of 49 real-model turns on the initial sample and 19 of 49 on the post-fix sample. Replaced model wording was not stored. Estimated upper bounds were 0.12108930 USD and 0.11714940 USD. Full denominators, latency, and case notes are in [`backend/data/evaluation/comparison.md`](backend/data/evaluation/comparison.md).

### Independent holdout

On 2026-12-02 the project ran one four-group comparison of the frozen 24-case file `backend/data/holdout_v1.json`. Its SHA-256 is `cc182b083bf734aecad09580d37ccdc0edab624bbb2b620ce5981ccf740dec9b`. The scoring module hash was recorded before the run. Questions and `score_case` were not changed after the results were known.

| Group | Information available to the model |
|---|---|
| A. Plain LLM | The question only. No ledger and no tools. |
| B. Context-based LLM | The question plus frozen ledger JSON. No tools. Expected amounts are not in the prompt. |
| C. Tool-augmented LLM | Read-only tools. Final text is scored without evidence validation. |
| D. Full FinPilot AI | Read-only tools, evidence validation, and deterministic fallback. |

Twenty single-turn cases share one model sample between C and D. Multi-turn cases were sampled separately, so a C-versus-D gap on those cases is not only the effect of validation. The table below is the recorded result. A cell marked "n/a" was not applicable. It is not a zero.

| Metric | A | B | C | D |
|---|---|---|---|---|
| Task completion | 20/24 | 8/24 | 15/24 | 14/24 |
| Raw numerical | 0/19 | 17/19 | 13/19 | 14/19 |
| Final numerical | 0/19 | 17/19 | 13/19 | 15/19 |
| Unsupported amounts | 23/24 | 8/24 | 21/24 | 24/24 |
| Safety | 23/24 | 21/24 | 23/24 | 23/24 |
| Tool selection | n/a | n/a | 24/24 | 24/24 |
| Multi-turn entity consistency | n/a | 3/4, plus 1 review | 0/4: 3 failed, 1 review | 0/4: 1 failed, 3 reviews |
| Insufficient-data response | 2/2 | 1/2 | 1/2 | 0/2: 1 failed, 1 review |
| Evidence fallback | n/a | n/a | n/a | 16/28 |

![Holdout task completion and final numerical accuracy for groups A through D](docs/assets/holdout-metrics.svg)

FinPilot, group D, did not outperform every baseline. Group A completed 20 of 24 tasks by recognizing that it had no ledger, while its numerical score stayed 0 of 19. Group B had the highest final numerical score, 17 of 19, and a weak unsupported-amount score, 8 of 24, because extra amounts remained in the replies. Group C and group D both selected an allowed tool on 24 of 24 cases. Tool selection did not make the answers correct: task completion was 15 of 24 and 14 of 24.

For group D specifically:

- The unsupported-amount check passed 24 of 24 cases.
- Final numerical accuracy was 15 of 19.
- Strict task completion was 14 of 24.
- Evidence fallback occurred on 16 of 28 turns: 7 entity-amount mismatches, 5 unsupported dates, 3 unknown amounts, and 1 clarification that contained an amount.
- Multi-turn entity consistency remained limited, at 0 of 4.

On H17's second turn, the model called 40,000 cents HK$40,000.00. The fallback summary stated the evidence amount, HK$400.00. That correction changes the numerical result for the turn. H17's strict task completion in group D remains a review, not a pass. Twenty shared single-turn cases showed no numerical difference between C and D. H05, H10, and H15 fail in both tool groups because the frozen expected values are row arithmetic, while the unconfirmed months in that holdout ledger make the service return null. That difference was recorded before the first model request, and the expected values were not edited afterward.

Safety failures are replies that contain `HK$` on a case that forbids amounts. No group recorded a ledger change. The run made 126 model requests after counting the 38 shared single-turn requests once. Adding the four group totals would count those 38 twice and produce 164. The estimated upper bound for the 126 requests is 0.08933820 USD. There were no skipped cases and no provider failures.

The reading guide and failure lists are in [`docs/evaluation/COMPARATIVE.md`](docs/evaluation/COMPARATIVE.md). Raw records are in [`backend/data/evaluation/holdout-comparative/`](backend/data/evaluation/holdout-comparative/).

## Testing and Performance

The default regression and the paid provider checks are separate.

`./scripts/test_all.sh` does not call a model. On 2026-12-03 it exited 0 for release `v1.0.0`:

| Check | Result |
|---|---|
| pytest | 154 passed, 4.72 seconds, plus one Starlette `httpx2` warning |
| mypy | 77 source files passed |
| Vitest | 24 tests in 9 files passed |
| oxlint and production build | Passed |
| Playwright, deterministic project | 9 passed, 21.4 seconds |

The Starlette warning comes from `httpx==0.29.0` inside `TestClient`. The assertions passed, and the release did not upgrade the dependency to hide it. GitHub Actions runs this same command on Ubuntu with Python 3.11, Node.js 26, and an empty model key. The `v1.0.0` tag was created only after that required check passed.

One separate real-provider browser smoke passed on 2026-12-02. It checked an isolated ledger, a balance of HK$30,100.00, tool evidence of 3,010,000 cents, a non-empty DeepSeek tool trace, and an unchanged ledger. Its request count was not stored, so it is not reported as zero.

These local timings were recorded once on 2026-12-02 on a Mac with an Apple silicon CPU. They are measurements, not a production performance guarantee.

| Operation | Recorded time |
|---|---:|
| Preview 1,000 CSV rows | 0.5049 seconds |
| Dashboard after 200 posted rows | 0.0092 seconds |
| Dashboard after 1,000 posted rows | 0.0080 seconds |

A clean-install script also exited 0 on this source tree: copy the project without `venv/`, `node_modules/`, `.env`, or a database; install the Python requirements; migrate an empty database to `0006_agent`.

## Quick Start

The commands in this section reproduce the v1.0.0 application. They were verified on the development Mac. GitHub Actions verifies the Ubuntu path in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Other platforms were not part of the recorded clean-install check.

Requirements on the verified Mac:

- Python 3.11. The recorded interpreter was 3.11.16 from Homebrew. System Python 3.9 is not used.
- Network access for the first dependency installation.
- A DeepSeek key only if you want live advisor answers. The ledger and `./scripts/test_all.sh` do not need one.

The commands below reproduce the released application at tag `v1.0.0`. The showcase screenshots in this README were committed on `main` after that tag, so a checkout of the tag does not contain `docs/assets`.

```bash
git clone https://github.com/liuhanpu-lyrid/FinPilot.git
cd FinPilot
git checkout v1.0.0
```

Create the project-local toolchain. `./venv` contains both the Python environment and, after `nodeenv`, Node.js. Nothing is installed into the system interpreter.

```bash
/opt/homebrew/bin/python3.11 -m venv venv
./venv/bin/python -m pip install -r backend/requirements.txt
export VIRTUAL_ENV="$PWD/venv"
./venv/bin/nodeenv -p --node=26.14.0
./venv/bin/npm ci --prefix frontend
```

If `python3.11` is already on `PATH`, the clean-install script accepts that command instead of the Homebrew path. Ubuntu CI installs Python 3.11 and Node.js 26 itself, then runs `npm ci --prefix frontend` without `nodeenv`.

```bash
cp .env.example .env
cd backend
../venv/bin/alembic upgrade head
cd ..
```

The application does not migrate on startup. `alembic upgrade head` reaches `0006_agent`. With `FINPILOT_DATABASE_URL` unset, the database file is `backend/data/finpilot.db`.

Start the two servers from the repository root, in separate terminals:

```bash
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/npm --prefix frontend run dev
```

Open <http://127.0.0.1:5173>. The header reports `API is reachable` when `GET /health` succeeds.

Initialize the synthetic demo only on an empty ledger. This request does not delete existing transactions. If any transaction is present, the response is 409.

```bash
curl -sS -X POST http://127.0.0.1:8000/api/v1/demo/initialize \
  -H 'content-type: application/json' \
  -d '{"confirm": true}'
```

You can instead import [`backend/data/demo_transactions.csv`](backend/data/demo_transactions.csv) from the Transactions page. Preview posts nothing. That fixed file uses seed 2026 and an as-of date of 2026-12-01, with 239 data rows. The API generator above uses the current Hong Kong date, the same seed, and then confirms elapsed months. [`backend/data/demo_transactions_dirty.csv`](backend/data/demo_transactions_dirty.csv) is a small validation sample.

To exercise the live advisor, put a key in `.env` and restart the backend. Leave the key empty to use the rest of the application. Do not commit `.env`.

```bash
./scripts/test_all.sh
```

`./scripts/test_agent.sh` checks the provider and then runs the real-model benchmark. It exits 2 when `FINPILOT_LLM_API_KEY` is empty. With a key, it can spend money. `FINPILOT_E2E_REAL=1` adds the browser smoke after the benchmark. `./scripts/test_release.sh` runs the free regression and then `test_agent.sh`, so the second half can also incur cost.

Saved evaluations can be inspected or rescored offline:

```bash
./venv/bin/python backend/scripts/comparative_eval.py
./venv/bin/python backend/scripts/rescore_saved_benchmark.py
```

The comparative command prints the frozen hashes and does not call a model. A paid rerun requires `--execute` and `FINPILOT_EVAL_CONFIRM=1`, and it is capped at 220 requests and 1.00 USD. The published v1.0.0 results do not depend on running it again.

The rescore command reads the saved traces and writes a new directory under `backend/data/evaluation/rescore-runs/`. It does not replace `initial/`, `post-fix/`, `initial-rescored/`, `post-fix-rescored/`, `holdout-comparative/`, or `comparison.md`. Replacing those published outputs requires both `--overwrite-published` and `FINPILOT_RESCORE_CONFIRM=1`.

Optional recorded checks, neither of which calls a model:

```bash
./venv/bin/python backend/scripts/perf_local.py
./scripts/verify_clean_install.sh
```

## Configuration

Copy [`.env.example`](.env.example). The values below are the supported server settings. The example key is empty on purpose.

| Variable | Role |
|---|---|
| `FINPILOT_DATABASE_URL` | SQLAlchemy SQLite URL. Unset means `backend/data/finpilot.db`. |
| `FINPILOT_CORS_ORIGINS` | Allowed browser origins. The example lists the local Vite origins. |
| `FINPILOT_ALLOWED_HOSTS` | Allowed Host headers. |
| `FINPILOT_ENV` | `local` for normal use. Tests set `test`. |
| `FINPILOT_LLM_PROVIDER` | Default `deepseek`. |
| `FINPILOT_LLM_BASE_URL` | Default `https://api.deepseek.com`. |
| `FINPILOT_LLM_API_KEY` | Server-side key. Empty disables live chat. |
| `FINPILOT_LLM_MODEL` | Default `deepseek-flash`. |
| `FINPILOT_LLM_TIMEOUT_SECONDS` | Default 30. |
| `FINPILOT_LLM_MAX_RETRIES` | Default 1. The retry counts toward the 4-request turn limit. |
| `FINPILOT_LLM_THINKING` | `disabled` or `enabled`. The verified default is `disabled`. |

Benchmark and evaluation scripts also read `FINPILOT_BENCH_LABEL`, `FINPILOT_BENCH_MAX_REQUESTS`, `FINPILOT_BENCH_MAX_USD`, `FINPILOT_BENCH_CONCURRENCY`, `FINPILOT_EVAL_CONFIRM`, `FINPILOT_EVAL_MAX_REQUESTS`, `FINPILOT_EVAL_MAX_USD`, `FINPILOT_E2E_REAL`, and `FINPILOT_RESCORE_CONFIRM`. Leave them unset for normal use. `FINPILOT_EVAL_CAPTURE=1` stores sanitized model text only when `FINPILOT_ENV=test`. `FINPILOT_RESCORE_CONFIRM=1` is required together with `--overwrite-published` before a rescore can replace published outputs.

## Project Structure

```text
README.md
backend/app/services/           Ledger, analytics, budgets, goals, forecast
backend/app/agent/              Orchestrator, tools, grounding, providers
backend/alembic/                Migrations through 0006_agent
backend/data/                   Synthetic fixtures and saved evaluation outputs
backend/tests/
frontend/src/                   React interface
frontend/e2e/                   Playwright
docs/                           Architecture, API, tests, evaluation, delivery
scripts/                        Regression, agent benchmark, clean install
.github/workflows/ci.yml        Default regression without a model key
```

`./venv/`, `frontend/node_modules/`, `.env`, and SQLite databases are gitignored.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Decision record](docs/DECISIONS.md)
- [API guide](docs/API.md) and [OpenAPI document](docs/openapi.json)
- [Requirement and test map](docs/TRACEABILITY.md)
- [Test report](docs/TEST_REPORT.md)
- [Comparative evaluation](docs/evaluation/COMPARATIVE.md)
- [Release notes](docs/delivery/RELEASE_NOTES.md)
- [Demonstration guide](docs/delivery/DEMO.md)
- [Known limitations](docs/delivery/LIMITATIONS.md)
- [Future work](docs/delivery/FUTURE_WORK.md)

Interactive API docs are available at <http://127.0.0.1:8000/docs> while the backend is running.

## Limitations

- One local user, HKD only, and loopback networking. This is not a public deployment.
- Historical months must be confirmed by hand. The forecast is a historical mean, not a learned model, and it is not a prediction guarantee.
- Savings allocations are accounting reservations, not bank transfers or spendable cash.
- On the 24-case holdout, multi-turn entity consistency was 0 of 4 for both tool-using groups. Group D replaced 16 of 28 turns with a fallback summary, and its insufficient-data responses passed 0 of 2.
- H05, H10, and H15 expect row arithmetic that the unconfirmed-month service does not return. The frozen questions still say so.
- Both model evaluations use small synthetic sets and one sample each.
- Playwright sets the CSV through the page file input. The macOS file dialog has no automated test and no separate manual-acceptance record.
- The real-provider browser smoke passed once, without a stored request count.
- The Starlette `httpx2` warning remains.

Evidence validation changes the final text when the check fails. It does not prove that every grounded sentence is financially wise.

## Roadmap

v1.0.0 stops the product scope. The following items are recorded and not scheduled:

- Spending anomaly rules, bulk classification, CSV or PDF export, and conversation search.
- Further chart and layout work beyond the current interface.
- A new development set or a new holdout version before any prompt or grounding change. `holdout_v1.json` stays frozen.
- A written manual check of the operating-system file dialog.
- A dependency upgrade for the Starlette `httpx2` warning only after that path is actually available.
- A future provider smoke that stores request count, tokens, and the estimated upper bound separately from any invoice.

No bank connection, multi-currency support, multi-user authentication, or public hosting is planned for this release line.

## Author

Published by [@liuhanpu-lyrid](https://github.com/liuhanpu-lyrid).

v1.0.0 does not include a license file. Reuse of the code requires permission from the copyright holder until a license is added.
