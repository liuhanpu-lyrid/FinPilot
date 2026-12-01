# 进度

## M0 与 M1 验收

状态：2026-12-01 终验通过，可以提交。分支仍是 `feat/m0-setup`。Python 3.11.16 与 Node.js v26.14.0 都在仓库根目录的 `./venv`。尚未提交、合并或推送。

本次执行结果：

- `backend` 目录中 `../venv/bin/pytest`：33 passed，1 条 Starlette 警告。警告说 TestClient 将来需要 `httpx2`，断言没有失败。
- `../venv/bin/mypy app`：25 个源文件通过。
- `frontend` 目录中 `npm test`：2 个文件、6 项通过。`npm run build` 通过。`oxlint` 通过。
- 空临时库 `alembic upgrade head`：版本 `0002_ledger`，表为 `users`、`accounts`、`categories`、`transactions`。外键打开，指向不存在用户的账户插入被拒绝。

已核对的 M1 行为：账户余额、交易增删改、退款上限与分类传播、转账成对写入和回滚、分类方向、期初日期边界、停用账户修正、有交易账户不可删除、金额精度、香港日期和客户端 `user_id` 拒绝。

已知限制：

- CSV 导入、Dashboard、预算、储蓄、预测和 AI 顾问尚未实现。
- 页面可以创建、删除转账组，并编辑普通交易；转账金额修改目前只在 `PATCH /transfers/{group_id}`。
- 页面列出分类。自定义分类通过 `POST /categories` 创建，页面还没有新增分类表单。
- 本地 `backend/data/finpilot.db` 含有验收时生成的合成账户，文件被 Git 忽略。

## M2–M5

未开始。
