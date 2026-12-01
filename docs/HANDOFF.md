# FinPilot 开发交接

M3B 已于 2026-12-02 终验通过。本文件随发布提交 `feat: complete M3B savings planning and cash flow forecasting` 入库。不要开始 M4，除非用户另行批准。

## 1. 当前里程碑

- 已发布：M0、M1，标签 `v0.1.0`；M2，标签 `v0.2.0`；M3A，标签 `v0.3.0`。
- M3B 已验收。发布提交信息是 `feat: complete M3B savings planning and cash flow forecasting`。计划标签是 `v0.4.0`。迁移头是 `0005_planning`。
- 下一里程碑是 M4：只读 AI Agent。未开始。
- 新会话必须重新执行 `git status` 和 `git log`，不要只依赖本文里的哈希。

## 2. M4 必须复用的服务

Agent 不接收数据库会话，也不新增第二套金额计算。工具运行器持有会话，并调用下面这些函数。金额继续是整数港仙，业务日期继续是 `Asia/Hong_Kong`。

| 工具 | 复用 |
|---|---|
| `get_financial_snapshot` | `finance.period_totals`、`finance.transfer_flows`、`ledger.list_accounts` |
| `list_transactions` | `ledger.list_transactions`，最多 100 条 |
| `summarize_spending` | `finance.category_totals`、`finance.merchant_totals`、`finance.month_slices` |
| `get_budget_status` | `budgets.list_budgets` |
| `forecast_cashflow` | `planning.forecast_cashflow` |
| `simulate_savings_plan` | `planning.simulate_savings`，不得写库 |
| `get_saved_goal` | `goals.goal_detail` |
| `list_savings_goals` | `planning.goal_collection` |
| `list_accounts` | `ledger.list_accounts` |
| `list_categories` | `ledger.list_categories` |

`planning.historical_baseline` 已经包含月份覆盖和有符号结余。预测与模拟不要再写一套汇总。异常检测仍是 P1，不要在 M4 实现。

## 3. 已验收的财务接口

- `GET/POST /goals`，`GET/PATCH /goals/{id}`，`POST /goals/{id}/allocations`，`POST /goals/simulate`
- `GET /forecasts/cashflow?horizon_months=1..12`
- Dashboard `active_goals`

预留不改交易和账户余额。模拟不保存。

## 4. 终验结果

- `backend` 目录 `../venv/bin/pytest`：85 passed，1 条 Starlette `httpx2` 警告，3.45 秒。
- `mypy app`：50 个源文件通过。`pip check` 无损坏依赖。
- 前端 Vitest：7 个文件、20 项通过。oxlint 退出码 0。生产构建通过。
- `0004_analytics` 升级到 `0005_planning` 后，原交易、期初余额和预算上限保持不变。

## 5. 实现入口

- 目标：[backend/app/services/goals.py](backend/app/services/goals.py)
- 预测与模拟：[backend/app/services/planning.py](backend/app/services/planning.py)
- 汇总：[backend/app/services/finance.py](backend/app/services/finance.py)
- 预算：[backend/app/services/budgets.py](backend/app/services/budgets.py)
- 账本：[backend/app/services/ledger.py](backend/app/services/ledger.py)
- 覆盖：[backend/app/services/coverage.py](backend/app/services/coverage.py)
- 接口：[backend/app/api/v1/goals.py](backend/app/api/v1/goals.py)、[analytics.py](backend/app/api/v1/analytics.py)
- 迁移：[backend/alembic/versions/0005_planning.py](backend/alembic/versions/0005_planning.py)

## 6. 仍未做

- 转账编辑界面。
- 自定义分类创建界面。
- 原生文件选择框的手动验收。
- 导入性能基准。
- Starlette TestClient 依赖警告。不要为此升级。
- M4 Agent，M5 集成。

## 7. 启动

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
./venv/bin/npm --prefix frontend run dev
```

`./venv/bin` 必须在 `PATH` 中。本地库如果停在 `0004_analytics`，先在 `backend` 目录执行 `../venv/bin/alembic upgrade head`。
