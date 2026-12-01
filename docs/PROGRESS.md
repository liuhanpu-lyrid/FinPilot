# 进度

## M0 与 M1 验收

状态：已合并到 `main`，提交 `ae607a5`（`Merge branch 'feat/m0-setup'`）。下面的测试数字来自合并前的终验，写交接文档时没有单独重跑这一组。

本次执行结果：

- `backend` 目录中 `../venv/bin/pytest`：33 passed，1 条 Starlette 警告。警告说 TestClient 将来需要 `httpx2`，断言没有失败。
- `../venv/bin/mypy app`：25 个源文件通过。
- `frontend` 目录中 `npm test`：2 个文件、6 项通过。`npm run build` 通过。`oxlint` 通过。
- 空临时库 `alembic upgrade head`：版本 `0002_ledger`，表为 `users`、`accounts`、`categories`、`transactions`。外键打开，指向不存在用户的账户插入被拒绝。

已核对的 M1 行为：账户余额、交易增删改、退款上限与分类传播、转账成对写入和回滚、分类方向、期初日期边界、停用账户修正、有交易账户不可删除、金额精度、香港日期和客户端 `user_id` 拒绝。

当时记录的限制里，CSV 导入已经由下面的 M2 工作取代。转账金额修改仍然只有 `PATCH /transfers/{group_id}`。分类列表在设置页，自定义分类仍通过 `POST /categories`。本地 `backend/data/finpilot.db` 被 Git 忽略。

## M2 CSV 导入与分类

状态：2026-12-02 验收已批准，并纳入发布提交 `feat: complete M2 CSV import and transaction classification`。2026-12-01 的 45 项 pytest 和临时 `PYTHONPATH` 只作为当时记录，下面的数字是批准前重新执行的结果。

执行结果：

- 在仓库根目录执行 `./venv/bin/python -m pip install -r backend/requirements.txt`。`python-multipart==0.0.34` 装进 `./venv`。随后 `./venv/bin/python -m pip check` 输出 `No broken requirements found.`。不设置 `PYTHONPATH` 时，`import multipart` 解析到 `venv/lib/python3.11/site-packages/multipart/__init__.py`。
- `backend` 目录中 `../venv/bin/pytest`：47 passed，1 条 Starlette `httpx2` 警告，用时 1.21 秒。断言没有失败。47 项包含原有导入测试，以及本次新增的演示文件一致性测试和商户规则更新、停用、删除测试。
- `../venv/bin/mypy app`：38 个源文件通过。
- 前端在 `PATH` 包含 `./venv/bin` 时执行 `npm test`：5 个文件、15 项通过。`npm run lint`（oxlint）退出码 0，没有报告问题。`npm run build` 先通过 `tsc -b`，再完成 Vite 生产构建。
- 空临时库 `FINPILOT_DATABASE_URL=sqlite:////tmp/finpilot-m2-accept.db ../venv/bin/alembic upgrade head` 到达 `0003_imports`。pytest 里的旧 M1 库升级测试同样通过。
- 演示初始化测试独立把全部交易金额加总，并与账户余额比较。固定时钟 2026-12-01 下写入至少 200 笔，退款都指向同账户原支出，金额不超过原支出，且至少有一笔跨月退款。账本已有交易时再次初始化返回 409，交易数不变。已入库 CSV 与 `build_demo_rows(2026-12-01, 2026)` 的字节一致，共 239 条数据行、11 笔退款、3 笔跨月退款。
- 浏览器验收使用临时库和 `http://127.0.0.1:8011`、`http://127.0.0.1:5176`，因为 8000 与 5173 上已有别的进程。设置页完成了规则校验、新增、编辑、停用、启用和确认后删除。导入向导完成了表头检查、列映射、预览、重复决定、提交和交易列表刷新。提交结果是写入 3、排除 1、非法 1，合计 5。账户余额为 -HK$130.50，与三笔入账金额之和一致。预览期间交易列表仍是空的。操作系统文件选择框不能由浏览器工具赋值，文件是通过页面文件输入的 change 事件放进去的，然后点击了向导按钮。

留给后续里程碑的限制：

- 转账编辑界面仍未实现。金额修改只有 `PATCH /transfers/{group_id}`。CSV 中的疑似转账必须排除后手工记账。
- 自定义分类创建界面仍未实现。设置页只有分类列表，创建仍通过 `POST /categories`。
- 操作系统原生文件选择框还没有完成手动验收。浏览器工具拒绝 `DOM.setFileInputFiles`；已完成的向导验收是把文件放进页面输入框后点击按钮。
- 导入性能基准还没有测量。不能报告 1,000 行预览耗时。
- Starlette TestClient 仍警告将来需要 `httpx2`。这不是升级依赖的理由。

## M3A Dashboard、预算与月份覆盖

状态：2026-12-02 验收通过，并纳入发布提交 `feat: complete M3A financial analytics and budget management`。

执行结果：

- `backend` 目录 `../venv/bin/pytest`：60 passed，1 条 Starlette `httpx2` 警告，2.43 秒。断言没有失败。
- `../venv/bin/mypy app`：45 个源文件通过。
- `../venv/bin/python -m pip check`：`No broken requirements found.`
- 前端 Vitest：6 个文件、18 项通过。oxlint 退出码 0。`npm run build` 通过，包含 `tsc -b`。Recharts 使生产包超过 500 kB，Vite 给出分块提示，构建本身成功。
- 空临时库 `alembic upgrade head` 到达 `0004_analytics`。另有测试把一份停在 `0003_imports`、含账户和交易的旧库升级到 head，原交易金额、描述和期初余额保持不变，并补上空的 `budgets` 与 `account_month_coverage`。
- 浏览器在 `http://127.0.0.1:5180` 对临时库 `8020` 验证：空 Dashboard 显示零值和当前余额 as of 2026-12-02，不画空图表。创建 M3A Bank 后确认 2026-11，再记一笔 HK$850 餐饮支出。覆盖退回未确认。Dashboard 切到 2026-11 后显示总支出 HK$850.00、有符号净支出 HK$850.00、结余 -HK$850.00，当前余额 -HK$850.00。Dining 预算 HK$1,000 显示 warning 和 85.00%。类别链接打开带分类和日期的交易列表。

留给后续里程碑的限制仍包括：转账编辑界面、自定义分类创建界面、原生文件选择框手动验收、导入性能基准、Starlette TestClient 警告。

## M3B 储蓄目标、模拟与现金流预测

状态：2026-12-02 终验通过。发布提交是 `feat: complete M3B savings planning and cash flow forecasting`。计划标签是 `v0.4.0`。

终验结果：

- `backend` 目录 `../venv/bin/pytest`：85 passed，1 条 Starlette `httpx2` 警告，3.45 秒。断言没有失败。
- `../venv/bin/mypy app`：50 个源文件通过。`../venv/bin/python -m pip check`：`No broken requirements found.`
- 前端 Vitest：7 个文件、20 项通过。oxlint 退出码 0。`npm run build` 通过，包含 `tsc -b`。Recharts 仍使生产包超过 500 kB，构建本身成功。
- 空库、停在 `0003_imports` 的旧库和停在 `0004_analytics` 且含交易与预算的旧库都能到 `0005_planning`。旧交易金额、描述、期初余额和预算上限保持不变，两张新表开始时是空的。
- 既有测试覆盖动态剩余月数、月末和截止日边界、完成与逾期、正负预留、预留不能为负、预留不改账本、多目标合计只比较一次共享能力、负数储蓄能力、0 到 3 个合格月、未确认月不向前补、跨月退款、超限削减拒绝、预测起始月和当前月余额假设、整数港仙舍入，以及模拟不写库。没有为这些口径重复加测试。
- 浏览器曾在临时库 `http://127.0.0.1:8030` 与 `http://127.0.0.1:5190` 验证演示数据。

## M4–M5

未开始。下一里程碑是 M4 AI Agent。
