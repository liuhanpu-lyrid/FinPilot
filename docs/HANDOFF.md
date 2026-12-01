# FinPilot 开发交接

M3A 已在 2026-12-02 通过终验。本文件随发布提交 `feat: complete M3A financial analytics and budget management` 入库。不要开始 M3B、M4 或 M5，除非用户另行批准。

## 1. 当前里程碑

- 已发布：M0、M1、M2，标签 `v0.2.0`，合并提交 `e517a2c`。
- M3A 已验收。发布提交信息是 `feat: complete M3A financial analytics and budget management`。计划标签是 `v0.3.0`。
- 下一里程碑是 M3B：储蓄目标、模拟和历史现金流预测。未开始。
- 新会话必须重新执行 `git status` 和 `git log`，不要只依赖本文里的哈希。

## 2. 已采纳口径

冲突时以 `plan.md` v1.1 为准。

- 所选月份只筛选收入、总支出、退款、有符号净支出和结余。当前余额是截至今天香港日期的余额，响应字段是 `balance_scope=current` 和 `balance_as_of`。
- 转账不进入收入、支出或结余。按账户筛选时单独返回转入和转出。
- 净支出保持有符号。预算已用金额是 `max(0, 类别净支出)`。80% 和 100% 用整数交叉相乘判断。展示百分比是两位小数字符串，可以四舍五入到与状态不同的数字。
- 环形图只用总支出。覆盖确认不把未确认月份的 Dashboard 数字改成 0。
- 账户期初日必须早于该月 1 日，且月份已结束，才能确认。交易日期变化会使新旧月份的确认都失效。修改期初余额或期初日会使该账户已确认月份失效。
- 预测、储蓄目标和 AI 顾问没有实现。

## 3. 终验结果

2026-12-02 执行：

- `backend` 目录 `../venv/bin/pytest`：60 passed，1 条 Starlette `httpx2` 警告，2.43 秒。
- `mypy app`：45 个源文件通过。`pip check` 无损坏依赖。
- 前端 Vitest：6 个文件、18 项通过。oxlint 退出码 0。生产构建通过。
- 空库和一份停在 `0003_imports` 的旧库都能到 `0004_analytics`。旧库中的交易和期初余额在升级后保持不变。
- 浏览器曾在临时端口验证空 Dashboard、覆盖确认、支出失效、85.00% warning 预算和类别钻取。

## 4. 实现入口

- 汇总：[backend/app/services/finance.py](backend/app/services/finance.py)
- 预算：[backend/app/services/budgets.py](backend/app/services/budgets.py)
- 覆盖：[backend/app/services/coverage.py](backend/app/services/coverage.py)
- 接口：[backend/app/api/v1/analytics.py](backend/app/api/v1/analytics.py)、[budgets.py](backend/app/api/v1/budgets.py)、[coverage.py](backend/app/api/v1/coverage.py)
- 迁移：[backend/alembic/versions/0004_analytics.py](backend/alembic/versions/0004_analytics.py)
- 页面：[frontend/src/pages/DashboardPage.tsx](frontend/src/pages/DashboardPage.tsx)、[BudgetsPage.tsx](frontend/src/pages/BudgetsPage.tsx)、[frontend/src/features/monthCoverage/CoveragePanel.tsx](frontend/src/features/monthCoverage/CoveragePanel.tsx)

`.cursor/rules/workflow.mdc` 与 `.cursor/rules/project.mdc` 仍然同时生效。月份覆盖组件不放在名为 `coverage/` 的目录里，因为 `.gitignore` 会忽略测试覆盖率目录。

## 5. 仍未做

- 转账编辑界面。
- 自定义分类创建界面。
- 原生文件选择框的手动验收。
- 导入性能基准。
- Starlette TestClient 依赖警告。不要为此升级。
- M3B 储蓄目标与现金流预测，M4 Agent，M5 集成。

## 6. 启动

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
./venv/bin/npm --prefix frontend run dev
```

`./venv/bin` 必须在 `PATH` 中，因为 npm 通过 `env node` 查找 Node.js。
