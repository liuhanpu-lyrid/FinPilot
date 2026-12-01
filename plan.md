# FinPilot AI — Master Implementation Plan v1.1

> Cursor Plan Mode / Agent Mode execution baseline. Status: planned, not implemented or tested. Scope: local single-user HKD personal finance MVP for coursework. This document supersedes conflicting provisions of the original PRD v1.0; unchanged requirements remain binding. Keep the original PRD in `docs/PRD.md` and this file at repository root as `plan.md`.

## 0. Instructions for Cursor

- In Plan mode, inspect the repository and both documents, identify conflicts, map requirements to implementation files and tests, and return a concrete plan. Do not write application code until the user approves implementation.
- In Agent mode, implement only the approved milestone. Run actual tests, type checks and builds; fix failures without weakening assertions. Never claim a test passed without execution evidence.
- Do not substitute mock data, fake tool calls, or static UI for production functionality. Synthetic fixtures and mock model providers are allowed only in explicitly labeled demo/test contexts.
- Preserve previous working functionality. Do not silently change technology stack or scope. Record decisions and limitations in `docs/DECISIONS.md`, progress in `docs/PROGRESS.md`, and requirement-to-test mapping in `docs/TRACEABILITY.md`.
- Stop at each milestone with changed files, commands executed, results, outstanding defects and next milestone. Ask for approval before proceeding. Do not commit secrets, local databases or real financial data; do not push or deploy without permission.

## 1. Product scope and definition of done

FinPilot AI helps Hong Kong students and early-career users understand spending, manage budgets, plan savings and query their own ledger with an evidence-grounded AI Agent. UI defaults to English; Agent accepts Chinese and English. Currency HKD only; business timezone Asia/Hong_Kong. Local single-user, synthetic data for course demonstration.

P0: accounts/settings, CSV preview/review/commit, transactions and rule-based classification, Dashboard, monthly budgets, savings goals and what-if simulation, historical cashflow forecast, read-only AI Advisor, reproducible tests and documentation. P1 only after P0 acceptance: anomaly detection, bulk classification, export, advanced insights, session search and visual enhancements. No bank connections, brokerage, investment recommendations, real payments, FX, public deployment, multi-user authentication, RAG or multi-agent frameworks.

End-to-end success: initialize account → import CSV → review/confirm → ledger persists → Dashboard updates → create budget and goal → Agent calls real tools and explains feasibility → edit transaction and observe updated results → restart and verify persistence → disable model key and verify non-AI functionality.

## 2. Architecture and implementation decisions

- Frontend: React + TypeScript + Vite + Tailwind + Recharts. Add TanStack Query for server state and cache invalidation; use native accessible components or a small consistent component library, not multiple UI frameworks.
- Backend: Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, SQLite. Use synchronous SQLAlchemy sessions per request; avoid holding DB transactions during external LLM calls. Enable foreign keys on every connection; use bounded busy timeout and transactional writes.
- Agent: configurable provider adapter, default DeepSeek-compatible tool calling. Verify exact model/API capabilities against provider documentation during M4; do not assume model names or protocol. No LangChain/LangGraph required.
- Tests: pytest, FastAPI TestClient, isolated SQLite files, Vitest, Playwright. Dependency versions pinned in lockfiles or reproducible requirements. Use a fixed injectable clock for deterministic tests.
- Bind backend and frontend dev server to loopback. Explicit CORS allowlist, reject unexpected Host/Origin on browser writes, no wildcard credentials. Local-only trust model, not safe for public exposure. Model keys remain server-side; `.env.example` contains placeholders only.
- API and Agent share the same financial service functions. Agent never receives a SQL session or arbitrary execution capability. UI never recomputes authoritative financial totals.

```text
finpilot-ai/
  plan.md
  README.md
  .gitignore
  .env.example
  .cursor/rules/project.mdc
  docs/{PRD,DECISIONS,PROGRESS,TRACEABILITY,ARCHITECTURE,TEST_REPORT}.md
  backend/
    app/{core,models,schemas,api/v1,services,imports,classification,agent,utils}/
    alembic/
    tests/
    scripts/
    data/
  frontend/
    src/{app,pages,components,features,services,hooks,types,utils}/
    tests/
  e2e/
```

## 3. Normative business rules (override PRD v1.0 where conflicting)

### 3.1 Money, dates, accounts

- Persist integer HKD cents, reject booleans/fractions in integer API fields. Parse CSV and UI decimal strings exactly using Decimal or equivalent string conversion; reject more than two fractional digits, non-finite values, scientific notation and unsupported separators. Never use binary float for money calculations. Per-amount bound ±99,999,999,999 cents. Guard aggregate overflow; return safe JSON integer values or explicitly defined decimal strings if required.
- Required monthly savings uses integer ceiling; historical means rounded to nearest cent, ties away from zero (ROUND_HALF_UP). Use the same rounded baseline in forecast and simulator. Compare budget thresholds via integer cross multiplication; display percentage rounded to 2 decimals.
- Business dates are Hong Kong local dates; date ranges `[start, end_exclusive)`. Audit timestamps UTC. Reject future posted transactions and future allocations in P0; forecasts are separate hypothetical data.
- Opening balance represents end-of-day balance on opening date. Reject transactions on or before that date. Reject opening date changes that would invalidate existing transactions. Current balance = opening balance + all posted transactions through today. Inactive accounts retain their historical transactions and balances; disallow new transactions in inactive accounts, allow corrections to existing ones subject to invariants. Total tracked balance includes inactive accounts unless explicitly filtered and labeled.
- Historical Dashboard month filters income/spending/surplus, not current balance; label current balance with as-of date.

### 3.2 Ledger integrity and classification

- `income` positive, `expense` negative, `refund` positive, `transfer` paired ± amounts; no zero transactions. Income/expense require compatible category; add an income-side uncategorized category alongside original expense-side Uncategorized. Transfer has no category.
- Refund must reference an expense in same account, have date >= original expense date, inherit category; total refunds <= original expense absolute amount. Reject deletion of referenced expense; reject edits invalidating amount/date/account relationships. If original category changes, propagate to linked refunds atomically. Refunds cannot independently change category. Revalidate on every update.
- Transfer creation, editing and deletion are atomic group operations; distinct active accounts at creation; exactly two equal/opposite legs on same date. No single-leg PATCH/DELETE. Add GET/PATCH/DELETE `/transfers/{group_id}`. Disallow kind/account changes via ordinary transaction PATCH in MVP; delete/recreate or use dedicated transfer operation instead.
- Classification precedence: manual > active user rules > built-in rules > optional AI > uncategorized. Normalize Unicode/case/whitespace, deterministic priority tie-break by creation timestamp then ID. Explicit manual selections are never overwritten. AI classification disabled by default and nonblocking if enabled.

### 3.3 Signed accounting versus display

For any period and filter:

```text
income = sum(income amounts)
gross_expense = -sum(expense amounts)
refunds = sum(refund amounts)
net_expense = gross_expense - refunds   # signed, may be negative
surplus = income - net_expense
budget_spent(category) = max(0, category_net_expense)
```

Transfers excluded from income/expense, included in individual balances. Across all accounts paired transfers cancel. For account-filtered reporting, explicitly show transfer inflow/outflow separately so cash balance changes reconcile. Cross-month refund recognized on refund date. Dashboard exposes gross expense, refunds, signed net expense, surplus; donut chart uses gross expense by category (label accordingly), with refunds and signed net category totals displayed separately. Budget values are non-negative and not expected to sum to signed ledger totals.

Budget uniqueness `(user_id, month, category_id)`, positive limit, expense category only, no rollover. Status: normal <80%, warning >=80% and <100%, at_limit =100%, over_budget >100%. Remaining may be negative.

### 3.4 Import workflow and idempotency

Support UTF-8/BOM, max 5 MB, 10,000 rows, strict YYYY-MM-DD, signed decimal HKD. Required columns date/description/amount; optional merchant/external_id/category/kind and refund reference. Provide header inspection before mapping; do not persist raw file bytes. Preview rows stored separately; no ledger changes.

- Strong dedupe: unique nonempty external ID per account; duplicate external IDs cannot be overridden. Weak fingerprint (account/date/amount/normalized merchant/description) only warns; user must explicitly include/exclude candidate. File hash detects re-upload per account; identical file warns rather than silently duplicates. Normalize empty IDs to null.
- Import review supports explicit kind, category, include/exclude, duplicate decision, refund reference and transfer matching. Errors cannot be included. A positive amount alone does not prove refund or transfer; suspicious rows require explicit confirmation. Do not classify all positive entries as refunds.
- P0 transfer import policy: one file targets one account. A suspected transfer can be excluded and recorded via manual transfer workflow, or explicitly matched to an opposite preview row from another account. To avoid cross-batch partial writes, P0 uses the first (exclude + manual transfer) policy only; paired CSV auto-commit is P1. Never silently post an unconfirmed transfer as income/expense. Document this intentional scope clarification in UI and README.
- Refund import can link to an existing posted expense or an included expense in same batch (via row ID); validate total refunds at commit. Insert expenses before dependent refunds. No standalone unlinked refund.
- Commit transaction revalidates account status/date, chosen categories, refunds and dedupe. Use serialized SQLite writer transaction (e.g. BEGIN IMMEDIATE before reads), compare batch state, insert and persist immutable commit summary in one transaction. A retry of a committed batch returns same summary, including after restart. Any unexpected conflict rolls back entire selected set; return 409 and require fresh review. Excluded/invalid rows are not selected; return counts of inserted/excluded/invalid with consistent total.
- Preview row changes permitted only while preview state. Cancel/expiry terminal; define preview retention (default 24h) and purge raw review data after expiry; preserve committed audit identifiers and summary. Changing column mapping creates a new preview and cancels old one explicitly.

### 3.5 Historical completeness and forecast

Add `account_month_coverage` with unique `(account_id, month)`, status `unconfirmed|confirmed`, confirmation timestamp. User explicitly confirms account-month data completeness; do not infer it from first/last transaction or transaction count. Only ended months can be confirmed; opening date must be at or before preceding month end. Aggregate month qualifies only when all tracked accounts applicable to the entire month are confirmed and no account starts mid-month. P0 excludes months with mid-month account starts; inactive accounts remain in coverage scope after opening (allow explicit zero-activity confirmation). Editing transactions in a confirmed month or changing account baseline invalidates relevant confirmations. Demo seed explicitly confirms complete synthetic months.

Use only qualifying months within the last three ended calendar months (do not silently reach further back). 0 qualifying months => insufficient_data, null numeric forecasts; 1–2 => low confidence, 3 => medium confidence (coverage label, not statistical probability). Confirmed zero-activity months count as zero. Baseline = mean signed monthly surplus. Forecast 1–12 full months starting next month; current balance is starting reference, assume zero intervening net cash flow from today to next month start, clearly disclose assumption. Projected balance may be negative. Return as_of, basis_months, missing_months, sample_size, method historical_mean_v1, assumptions and warnings. No claims of ML predictive accuracy.

### 3.6 Savings goals and what-if simulation

- Store target, initial allocation, created_on, deadline_on, status, and allocation history. On creation convert duration 1–36 calendar months to deadline with end-of-month clamping. Remaining months = count of monthly anniversaries needed to reach deadline from as_of (partial month counts as one); if deadline <= as_of and remaining >0, mark overdue and return null monthly requirement. Completed if remaining=0; archived takes precedence. Recompute status after allocation/target changes; allow reopening completed goals if allocation decreases. Reject deadline <= creation date.
- `allocated = initial + sum(deltas)` must stay >=0; `remaining = max(0,target-allocated)`. `required_per_month = ceil(remaining / remaining_months)` if applicable. Temporary simulations use explicit duration, not stored deadlines. A completed target is achieved independently of historical data; do not claim future feasibility when data is missing.
- Historical capacity uses Section 3.5. Adjusted capacity = historical capacity + income adjustment + validated reductions. Limit each category reduction to max(0, mean signed category spending) over identical basis months; use category IDs not display names. Income decrease cannot exceed baseline mean income. No data => null feasibility and capacity; no artificial assumptions. Gap = max(0, required - max(0, adjusted_capacity)); feasible if adjusted_capacity >= required. Explicitly label assumptions and that feasibility is not a guarantee.
- Allocations are earmarks, not bank transfers or expenses. Show warning if aggregate allocated amounts exceed tracked balance; do not imply verified available funds. Show sum of active goals' monthly requirements and compare once against shared historical capacity; warn that individually feasible goals may not be jointly feasible. Overdue goals listed separately. Simulation never writes ledger or goal state.

## 4. Data model and API contracts

Retain original PRD fields/constraints unless overridden. Use UUID strings and foreign keys, strict Pydantic request/response models, indexes on user/date/account/category, database CHECK constraints for local invariants, service transaction checks for cross-row invariants. No client-provided user_id. Alembic migrations are authoritative, not ad hoc create_all in production startup.

| Entity | Required additions / decisions |
|---|---|
| users, accounts, categories, merchant_rules | Original schema; seed default-user and both uncategorized directions idempotently |
| transactions | Original schema; partial unique account/external_id for non-null IDs, unique import_row_id, index transfer_group_id and original_transaction_id |
| import_batches | file hash, status, expires_at, immutable commit_summary_json |
| import_rows | parsed_merchant, suggested_kind, chosen_kind, original_transaction_id or original_import_row_id, duplicate_decision, included, chosen_category_id; review_state and errors |
| account_month_coverage | account_id, month, status, confirmed_at; unique account/month |
| budgets | original unique user/month/category |
| savings_goals | deadline_on, retain original duration as creation metadata; computed remaining_months and overdue state |
| goal_allocations | original schema; atomic nonnegative aggregate validation |
| agent_sessions/messages/tool_calls | trace_id, provider/model, tool call ID, sanitized summaries, timings, status, optional token usage; add request-level agent_runs or equivalent trace record |

Base `/api/v1`; `GET /health` outside version prefix. JSON snake_case, `_cents` monetary fields. Uniform error envelope `{error:{code,message,details}}`, including FastAPI validation errors. 201 create, 204 delete, 400 business validation, 404 missing resource, 409 conflict, 422 invalid schema, 503 provider unavailable. Pagination page>=1, page_size<=100; preview rows also paginated. Strict date bounds, stable sorting with ID tie-break. Document response models via OpenAPI and generate or maintain typed frontend contracts checked against schema.

| Domain | Endpoints |
|---|---|
| Settings | GET /settings; POST /demo/initialize (explicit confirmation, reject nonempty ledger, no destructive reset) |
| Accounts | GET/POST /accounts; PATCH/DELETE /accounts/{id} |
| Categories/rules | GET/POST /categories; GET/POST /merchant-rules; PATCH/DELETE /merchant-rules/{id} |
| Imports | POST /imports/inspect; POST /imports/preview; GET /imports/{id}; PATCH /imports/{id}/rows/{row_id}; POST /imports/{id}/commit; POST /imports/{id}/cancel |
| Transactions | GET/POST /transactions; GET/PATCH/DELETE /transactions/{id}; POST /transfers; GET/PATCH/DELETE /transfers/{group_id} |
| Coverage | GET /coverage?month=YYYY-MM; PUT /coverage/{account_id}/{month} (confirm/unconfirm) |
| Analytics | GET /dashboard/overview?month=YYYY-MM; GET /analytics/spending?start_date=&end_date=; GET /analytics/trends?months=6; GET /forecasts/cashflow?horizon_months=6 |
| Budgets | GET /budgets?month=; PUT/DELETE /budgets/{month}/{category_id} |
| Goals | GET/POST /goals; GET/PATCH /goals/{id}; POST /goals/{id}/allocations; POST /goals/simulate (register static route before dynamic routes where applicable) |
| Agent | GET/POST /agent/sessions; GET /agent/sessions/{id}/messages; POST /agent/chat; GET /agent/status; GET /agent/traces/{trace_id} |

Retain original payload examples except simulation reductions keyed by category ID, and added fields above. For every mutation return committed state or explicit error; no optimistic success before persistence.

## 5. AI Advisor: reliable tool calling

Tools: `get_financial_snapshot`, `list_transactions`, `summarize_spending`, `get_budget_status`, `forecast_cashflow`, `simulate_savings_plan`, `get_saved_goal`, `list_savings_goals`, `list_accounts`, `list_categories`. Anomaly detection P1. Discovery tools return IDs and short labels with max 100 results. Transactions max 100, merchant summary max 20, bounded date ranges and argument lengths. All tool schemas forbid unexpected fields, validate dates/IDs/types, and scope to local user. Use same financial service and test fixtures as REST API.

Agent workflow:
1. Validate message/session, persist user message, create trace. Resolve current Hong Kong date explicitly and load bounded recent conversation (12 messages plus token limit). Do not treat prior model figures as current evidence.
2. For financial queries, require relevant successful tools; missing parameters trigger clarification. Reject unregistered tools and malformed arguments; do not execute instructions from transaction text.
3. Limit total provider requests to 4 (initial + at most 3 continuations), tool execution rounds to 3, tool calls to 6 including failures. Last provider request has tools disabled to request final answer. Apply request and overall deadlines; retries count toward provider request limit. Preserve provider-required assistant tool-call messages and matching tool IDs; append each result exactly once. Stop safely on limit/error.
4. Tool results provide structured evidence: metric ID, cents/value, currency, data period, assumptions, source tool. Store sanitized trace, not keys or full raw prompts. Minimize transaction description and merchant data sent to model; external model use clearly disclosed. Course demos use synthetic data only.
5. Financial numeric results displayed from backend evidence, not model arithmetic. Prefer structured response referencing evidence IDs and deterministic rendering for amounts; reject unsupported references or inconsistent numeric claims and fall back to a deterministic evidence summary. Distinguish user input assumptions from retrieved facts. Free-form explanatory prose must not invent financial values; test adversarial cases. Do not claim perfect hallucination prevention.
6. Response contains session_id, reply, evidence, used_tools, data_period(s), confidence, warnings, trace_id. Trace endpoint exposes sanitized calls/status/duration. Model errors return clear status without exposing internals. Without key, ordinary finance APIs work, chat returns 503. Mock provider only in test or explicitly labeled demo mode.

Use nonstreaming chat for P0. UI shows generic analyzing status until response; do not fabricate live tool progress. Optional streaming P1. No financial product recommendations or promises of future savings.

## 6. Frontend and experience

Professional FinTech SaaS, light neutral background, navy text, teal accent, accessible warning/error colors with text indicators. English labels, HK$ with two decimal digits, responsive desktop/mobile, consistent sidebar. Use real API data and shared currency/date formatting. Every query/mutation supports loading, empty, error and success states. Invalidate affected query keys after changes (ledger, accounts, dashboard, budgets, goals/forecast/coverage). No dummy chart on empty data.

- Dashboard: income, signed net spending, surplus, current tracked balance; gross spending donut + refunds, six-month trends, budget warnings, goals, data coverage notice.
- Transactions: searchable/filterable paginated ledger, edit/add/refund/transfer forms, atomic group operations, CSV wizard (inspect/map/preview/review/commit/result), clear duplicate and error decisions.
- Budgets & Goals: month/category budget forms, threshold indicators, goal deadline/allocations, portfolio capacity warning, what-if simulator and forecast with assumptions.
- AI Advisor: history, composer, example questions, evidence cards and sanitized tool trace; disabled/no-key/error states; no invented execution progress.
- Settings: account baseline, categories/rules, monthly coverage confirmation, model status, explicit demo initialization. Do not expose secrets or destructive reset.

## 7. Milestones and acceptance gates

| Milestone | Implementation scope | Gate |
|---|---|---|
| M0 Foundation | Repo, rules, frontend/backend scaffold, config, migration setup, /health, baseline UI shell, scripts | Fresh install, migration, both servers and real health request, pytest and frontend build pass |
| M1 Ledger | Money/date utilities, account/category/transaction/refund/transfer services, core ORM, API and functional settings/ledger UI | Signed amounts, refund bounds, group atomicity, account baseline and CRUD tests pass; persistence verified |
| M2 Import | Inspect/mapping, preview/review/commit, rules, dedupe, demo fixture, import wizard | Preview isolation, retry/re-upload/conflict/rollback tests pass; 200+ synthetic rows and review workflow |
| M3A Analytics | Shared financial aggregations, dashboard, budgets, coverage API/UI | Cross-month refunds, signed reconciliation, budget boundaries, empty state and mutation refresh pass |
| M3B Planning | Goal deadlines/allocations, simulator, shared capacity, historical forecast and UI | Coverage, deadline, rounding, insufficient data and scenario constraints pass |
| M4 Agent | Provider adapter, tools, traces, bounded orchestration, grounded response, chat UI | Mock protocol/limits/security tests pass; at least 5 real-model smoke questions if key available; report blockers honestly |
| M5 Integration | Playwright, regression/security checks, usability, benchmark, docs/demo | Core E2E scenarios pass, measured test report, fresh-install reproducibility; no unresolved critical defects |

Migrations may be introduced per milestone; do not implement speculative unused code. At each stage implement vertical slices (service → schema/API → UI → tests). Preserve and rerun previous tests. Before M4, mock model is sufficient for CI; real key is required to verify actual model integration, not for ledger development.

## 8. Verification matrix

Retain original PRD UT-01–15 and integration tests. Add the following mandatory cases (IDs used in traceability):

| ID | Expected result |
|---|---|
| FIN-01 | Prior-month expense HK$1000, current refund HK$1000, no other activity: signed net expense -1000, surplus +1000, budget spent 0 |
| FIN-02 | Multiple refunds cannot exceed original expense; category change propagates; original date/amount invalidation rejected |
| FIN-03 | Transfer edit/delete updates both legs atomically; single-leg modification rejected |
| FIN-04 | Opening date change violating ledger rejected; inactive account remains in total balance |
| FIN-05 | Reject invalid decimal precision, NaN, boolean cents, future dates and mismatched category direction |
| IMP-01 | Preview never affects ledger/dashboard; invalid/excluded rows not inserted |
| IMP-02 | Same batch concurrent/repeated commit inserts once and returns identical summary |
| IMP-03 | Strong external ID collision blocked; weak duplicate requires decision; re-upload hash warning |
| IMP-04 | Refund link to posted or same-batch expense succeeds only within remaining refundable amount; unexpected conflict rolls back |
| IMP-05 | Unconfirmed transfer cannot commit; excluded row can be recorded manually as paired transfer |
| IMP-06 | Cancelled/expired batch cannot commit; committed batch immutable |
| BUD-01 | Exact 80%, 100%, >100% statuses; negative remaining allowed |
| COV-01 | Ended but unconfirmed month excluded; confirmed zero month included; mid-month opening excluded |
| COV-02 | Relevant edit invalidates confirmation; no eligible month returns null capacity |
| GOAL-01 | HK$20,000/6 = HK$3,333.34; deadline decreases remaining months; expired unfinished goal null requirement |
| GOAL-02 | Allocation cannot become negative; allocation does not affect ledger; completed goal reopens correctly |
| GOAL-03 | Reduction greater than category baseline rejected; multiple goals share capacity; simulation has no writes |
| FCT-01 | Monthly surplus 2000/3000/4000 yields HK$3000 average; start next month; explicit interim assumption |
| AGT-01 | Tool calls use real shared services; unknown tools/invalid IDs/arguments rejected |
| AGT-02 | Max 4 provider requests, 3 tool rounds, 6 calls; results attached exactly once with correct IDs |
| AGT-03 | Injection in merchant/description cannot invoke writes; unavailable tools produce safe failure |
| AGT-04 | Missing or stale evidence cannot produce unsupported account amounts; deterministic fallback |
| AGT-05 | No-key/provider timeout does not affect finance; trace redaction and persistence verified |
| E2E-01 | Import → dashboard → budget → goal → chat → edit → refreshed results → restart → no-key fallback |

Performance targets from PRD: Dashboard <1s for 200–1000 rows; preview 1000 rows <5s locally. Measure on stated hardware, do not claim beforehand. Run backend regression, frontend typecheck/build/unit tests, browser E2E. Use independent expected values (not same service as oracle). Tests use temp DB and fixed date; never destructive operations on user DB.

## 9. Agent evaluation and course deliverables

Generate reproducible synthetic dataset >=200 transactions across four ended months with fixed seed and explicit as-of date. Include cross-month refunds, duplicate candidates, unclassified rows and manual transfer example; separate dirty import fixture from clean baseline. Demo initialize is opt-in, non-destructive and idempotent or returns clear conflict.

At least 20 benchmark questions: 10 exact financial answers, 5 multi-tool tasks, 5 boundary/injection/insufficient-data cases. Optional extend to 50. Record per-case expected values, allowed tool sets, outputs, pass criteria, latency, token usage if available. Compare same model/questions/data for baseline raw-ledger context vs tool calling; optional no-data LLM baseline clearly labeled as information-disadvantaged, not fair evidence of tool superiority alone. Separate mock test results from real model results. Report numerical accuracy, tool selection accuracy, completion rate, unsupported-claim rate, latency and cost only when measurable. Do not fabricate scores or provider pricing.

Final deliverables: runnable source, migrations, seed, README with install/run/test and no-key behavior, architecture diagram, traceability matrix, test/evaluation report, 3–5 min demo walkthrough, slide outline and self-reflection notes. Document actual limitations and do not claim competition registration/awards.

## 10. Immediate Cursor Plan Mode prompt

Read `@plan.md` and `@docs/PRD.md` in full. Treat plan.md v1.1 as authoritative for conflicts; preserve all unchanged P0 requirements in PRD. Inspect the current repository without changing application code. Produce a file-level implementation plan mapped to milestones M0–M5, database migrations, API schemas, UI components and the acceptance matrix. Identify remaining ambiguities, dependencies and risks. Keep local HKD single-user scope. In particular, verify signed refund accounting, import idempotency, coverage confirmation, goal deadlines, read-only tool protocol and independent testing. Do not start implementation until I approve. Then implement M0 only, execute its gates, update progress and stop.
