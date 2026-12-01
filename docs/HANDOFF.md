# FinPilot 开发交接

M2 已在 2026-12-02 批准。本文件随发布提交 `feat: complete M2 CSV import and transaction classification` 入库。不要开始 M3A、M3B、M4 或 M5，除非用户另行批准。

## 1. 当前里程碑

- 已完成并批准：M0、M1、M2。
- 下一里程碑：M3A Dashboard、预算与覆盖确认。未开始。
- 货币只有 HKD，业务时区是 `Asia/Hong_Kong`，界面英文。本地单用户，没有银行连接或公网部署。

## 2. 权威文档

冲突时以仓库根目录 `plan.md` v1.1 为准。`docs/PRD.md` 中未被 plan 覆盖的 P0 仍然有效。进度和本文只记录实现状态。

M2 已采纳的覆盖：

- 导入先有 `POST /imports/inspect`，再预览。
- P0 不从 CSV 自动配对转账。疑似转账排除后用 `POST /transfers` 手工记账。
- 演示月份覆盖确认留到 M3A。M2 不建 `account_month_coverage`。
- AI 分类保持关闭。

## 3. Git

发布前核对：

- 功能分支：`feat/m2-import`。
- 发布前的 `HEAD` 是 `d1fb52d`（workflow 规则）。M2 实现提交信息是 `feat: complete M2 CSV import and transaction classification`。
- 当时 `main` 与 `origin/main` 都是 `ae607a5`。标签 `v0.2.0` 当时不存在。
- 远程是 `https://github.com/liuhanpu-lyrid/FinPilot.git`。
- 新会话必须重新执行 `git status` 和 `git log`，不要依赖本文里的哈希判断工作区是否干净。

## 4. 已验证结果

2026-12-02 批准前执行：

- `./venv/bin/python -m pip install -r backend/requirements.txt` 成功。`pip check` 无损坏依赖。不设置 `PYTHONPATH` 时 `import multipart` 成功。
- `backend` 目录 `../venv/bin/pytest`：47 passed，1 条 Starlette `httpx2` 警告，1.21 秒。
- `../venv/bin/mypy app`：38 个源文件通过。
- 前端在 `PATH` 包含 `./venv/bin` 时：Vitest 5 个文件、15 项通过；oxlint 退出码 0；`npm run build` 通过，其中包含 `tsc -b`。
- 空库迁移到达 `0003_imports`。旧 M1 库升级测试通过。
- 演示初始化写入 239 行，含 11 笔退款和 3 笔跨月退款。独立加总与账户余额一致。已有交易时再次初始化返回 409。
- 浏览器在临时库上完成商户规则编辑、停用、启用和确认删除，以及导入向导的映射、预览、重复决定、提交和余额刷新。余额为 -HK$130.50。

## 5. 实现入口

- 导入：`backend/app/imports/service.py`、`parsing.py`、`demo.py`，路由 `backend/app/api/v1/imports.py`。
- 分类：`backend/app/classification/rules.py` 与 `builtin.py`。用户规则 API 在 `backend/app/api/v1/merchant_rules.py`。
- 入账仍走 `app.services.ledger.create_transaction`。不要另写金额或退款计算。
- 迁移：`backend/alembic/versions/0003_imports.py`。
- 前端：`frontend/src/features/import/ImportWizard.tsx`、`frontend/src/features/rules/MerchantRules.tsx`。
- 合成数据：`backend/data/demo_transactions.csv` 与 `backend/data/demo_transactions_dirty.csv`。生成命令在 README。

约定仍有效：金额是整数港仙；预览不入账；提交原子且幂等；手工分类不被规则覆盖；转账成对；退款必须引用同账户支出。Dashboard、预算和 AI 顾问仍是占位页。

## 6. 留给后续里程碑的限制

- 转账编辑界面。API 已有 `PATCH /transfers/{group_id}`。
- 自定义分类创建界面。API 已有 `POST /categories`。
- 操作系统原生文件选择框的手动验收。自动化工具不能调用 `DOM.setFileInputFiles`。
- 导入性能基准。不要报告未测量的 1,000 行预览耗时。
- Starlette TestClient 依赖警告。不要为此做无关升级。

## 7. 启动与验证

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
./venv/bin/npm --prefix frontend run dev
```

`./venv/bin/npm` 的 shebang 使用 `env node`，所以 `./venv/bin` 必须在 `PATH` 中。

后端在 `backend` 目录：

```bash
../venv/bin/pytest
../venv/bin/mypy app
../venv/bin/python -m pip check
```

## 8. 下一步

M2 发布检查点完成后停止。不要实现 M3A。下一会话先读取 `plan.md`、`docs/PRD.md`、`docs/PROGRESS.md`、`docs/TRACEABILITY.md`、本文和 `README.md`，再核对实际 Git 状态。
