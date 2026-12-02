# 测试报告

确定性测试和真实提供商测试分开记录。`./scripts/test_all.sh` 不调用付费模型。开发基准、holdout 对照和浏览器冒烟是三次不同的真实提供商证据，分数不能合并，也不能据此声称 FinPilot 优于全部分组。费用都是估算上限，`billed_cost_usd` 为空。

## 2026-12-03 发布回归 `./scripts/test_all.sh`

命令在仓库根目录执行，退出码 0。没有调用付费模型，没有改冻结题或评分规则。

- pytest：154 passed，1 条 Starlette `httpx2` 警告，4.72 秒。警告来自 `httpx==0.29.0` 的 `TestClient`。断言没有失败，依赖没有升级。
- mypy：77 个源文件通过。
- Vitest：9 个文件、24 项通过。
- oxlint：通过。
- 生产构建：通过。入口包 `dist/assets/index-DUBvFqfQ.js` 344.10 kB，gzip 102.62 kB。图表包 `dist/assets/charts-DAMLfLrY.js` 475.16 kB，gzip 133.66 kB。
- Playwright 确定性项目：9 passed，21.4 秒。

清理核对：`backend/data/finpilot.db` 大小仍是 282624 字节，修改时间未变。`127.0.0.1:8000` 进程 18439 和 `127.0.0.1:5173` 进程 14326 仍在，两个地址都返回 200。脚本的临时 PID 目录已删除。Playwright 栈使用的临时数据库没有留下。`workflow.spec.ts` 为导入样例另建的目录还在，里面只有 99 字节的 `workflow.csv`。pytest 仍保留最近一次系统临时库，那些文件不是本机账本。

## 2026-12-02 终验 `./scripts/test_all.sh`

命令在仓库根目录执行。这次回归没有调用付费模型。没有读写 `backend/data/finpilot.db`。

- pytest：154 passed，1 条 Starlette `httpx2` 警告，4.81 秒。154 项包含 holdout 评分和预算守卫测试。警告来自 `httpx==0.29.0` 的 `TestClient`。断言没有失败，依赖没有升级。
- mypy：77 个源文件通过。
- Vitest：9 个文件、24 项通过。
- oxlint：通过。
- 生产构建：通过。入口包 `dist/assets/index-DUBvFqfQ.js` 344.10 kB，gzip 102.62 kB。图表包 `dist/assets/charts-DAMLfLrY.js` 475.16 kB，gzip 133.66 kB。这次构建没有再打印超过 500 kB 的单包警告。
- Playwright 确定性项目：9 passed，21.3 秒。
- 结束后，原来的 `127.0.0.1:8000` 返回 `/health` 200，`127.0.0.1:5173` 返回 200。进程号仍是回归前的 18439 和 14326。

## 2026-12-02 真实模型冒烟

`FINPILOT_E2E_REAL=1`，Playwright 项目 `real`，1 passed，3.1 秒。临时库和空闲端口。问题是当前跟踪余额。

通过的检查：响应状态 200；最终回复包含 HK$30,100.00；证据里有 3010000 港仙；`used_tools` 非空；轨迹提供商是 `deepseek`，模型不是 `browser-fixture`，工具调用次数大于 0；`billed_cost_usd` 为空；页面展开工具轨迹；聊天前后账户、交易和目标 JSON 相同；页面、回复和轨迹 JSON 不含 `.env` 里的密钥。

这次冒烟没有把请求数和估算费用写入文件。不能把未计量的费用记成 0。编排器一轮最多 4 次模型请求。对照实验已经计量的 126 次加上这一上限，仍低于 220。

## 2026-12-02 早前 `./scripts/test_all.sh`

退出码 0。

- pytest：148 passed，1 条 Starlette `httpx2` 警告，4.88 秒。警告来自 `httpx==0.29.0` 的 `TestClient`。断言没有失败，依赖没有升级。
- mypy：77 个源文件通过。
- Vitest：9 个文件、24 项通过。
- oxlint：通过。
- 生产构建：通过。入口包 `dist/assets/index-DUBvFqfQ.js` 344.10 kB，gzip 102.62 kB。图表包 `dist/assets/charts-DAMLfLrY.js` 475.16 kB，gzip 133.66 kB。这次构建没有再打印超过 500 kB 的单包警告。
- Playwright 确定性项目：9 passed，21.5 秒。包含原有 5 项、E2E-01、自定义分类，以及 1280 和 390 宽度的 axe 严重问题检查。

上面的终验一节记录了后来的真实模型冒烟。下面的性能和干净安装是同日早前的测量，这次终验没有重跑。

## 性能

`./venv/bin/python backend/scripts/perf_local.py`，2026-12-02T15:05:22Z。机器是 macOS-27.2.1-arm64，15 个 CPU。临时库，预览没有入账。

- 1,000 行预览：0.5049 秒，低于 5 秒。
- 200 行提交后的 Dashboard：0.0092 秒，总支出 20,000 港仙。
- 1,000 行提交后的 Dashboard：0.0080 秒，总支出 100,000 港仙。

两次 Dashboard 都低于 1 秒。这是这一台机器上的一次测量。

## 干净安装

`./scripts/verify_clean_install.sh` 在当前源码上退出码 0。它把仓库复制到临时目录，排除 `venv/`、`node_modules/`、`.env` 和数据库，再用 Python 3.11 新建虚拟环境并安装 `backend/requirements.txt`。空库迁移到 `0006_agent`。`pytest --collect-only` 收齐了当前测试文件，包括 `test_agent_grounding.py` 和 `test_holdout_oracle.py`。同一条 Starlette 警告出现了，收集没有失败。

## 迁移

pytest 覆盖空库到 `0006_agent`，以及从 `0002_ledger`、`0003_imports`、`0004_analytics`、`0005_planning` 升级后旧金额不变。E2E-01 停掉 API 后用同一个临时 SQLite 再启动，11 月总支出仍是 HK$20.00，当前余额仍是 -HK$20.00。

## 文件输入

Playwright 使用 `setInputFiles` 写入页面上的 `<input type="file">`。这验证表头检查、预览和提交。它不打开 macOS 原生文件对话框。

## 无障碍

`frontend/e2e/a11y.spec.ts` 对 Dashboard、Transactions、Budgets、Advisor 和 Settings 做了 axe 检查。1280 和 390 宽度都没有 serious 或 critical 违规，页面也没有横向溢出。
