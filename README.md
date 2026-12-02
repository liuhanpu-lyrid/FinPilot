# FinPilot AI

面向香港学生和初入职场用户的本地单用户港币账本。M4 发布只读 AI 顾问：健康检查、账户基准、分类、交易、退款、成对转账、CSV 预览导入、商户分类、Dashboard、分类预算、月份覆盖确认、储蓄目标、历史均值现金流预测、储蓄模拟，以及只读 AI 顾问。发布标签是 `v0.5.0`。

界面语言是英文。业务时区是 `Asia/Hong_Kong`，货币是 HKD。没有模型密钥时，已实现的财务功能仍然可用。AI 顾问页面会说明密钥缺失，聊天接口返回 503。

## 环境隔离

Python 3.11 和 Node.js 都安装在仓库根目录的 `./venv` 中，不写入系统解释器。`venv/` 已被 Git 忽略。前端包安装在 `frontend/node_modules/`，同样只存在于本仓库并被忽略。

已验证的本地运行时：

- Python 3.11.16，解释器来自 Homebrew，虚拟环境位于 `./venv`
- Node.js v26.14.0 与 npm 11.21.3，由 `nodeenv` 安装到同一个 `./venv`

## 安装

在仓库根目录执行：

```bash
/opt/homebrew/bin/python3.11 -m venv venv
./venv/bin/python -m pip install -r backend/requirements.txt
export VIRTUAL_ENV="$PWD/venv"
./venv/bin/nodeenv -p --node=26.14.0
./venv/bin/npm ci --prefix frontend
```

可以复制 `.env.example` 为 `.env`。示例文件只有空的模型配置。不创建 `.env` 时，数据库默认使用 `backend/data/finpilot.db`。

## 启动

开启两个终端，都从仓库根目录运行：

```bash
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```bash
./venv/bin/npm --prefix frontend run dev
```

后端只监听 `127.0.0.1:8000`，前端只监听 `127.0.0.1:5173`。浏览器打开 <http://127.0.0.1:5173>。页头会请求 `GET /health`，成功时显示 API is reachable。

## 测试

三条命令都从仓库根目录执行，失败时返回非零退出码。它们只清理自己启动的临时进程和临时数据库，不改 `backend/data/finpilot.db`，也不停止已经在 `8000` 或 `5173` 上运行的开发服务。

```bash
./scripts/test_all.sh
./scripts/test_agent.sh
./scripts/test_release.sh
```

`test_all.sh` 不调用付费模型。它运行后端 pytest、mypy、前端 Vitest、oxlint、生产构建，以及使用确定性 browser provider 的 Playwright。浏览器测试使用临时库和空闲端口。

`test_agent.sh` 先运行 `backend/scripts/check_provider.py`，再在隔离库上运行真实模型基准。没有 `FINPILOT_LLM_API_KEY` 时退出码是 2。默认最多 220 次模型请求、估算上限 2 美元、并发 1。可用这些变量覆盖：

```bash
FINPILOT_BENCH_LABEL=initial
FINPILOT_BENCH_MAX_REQUESTS=220
FINPILOT_BENCH_MAX_USD=2
FINPILOT_BENCH_CONCURRENCY=1
```

并发被限制在 1 到 3。验收库是 SQLite，默认一次只跑一个问题。`FINPILOT_E2E_REAL=1` 时，脚本最后才额外跑一条真实模型的浏览器冒烟。

`test_release.sh` 先跑 `test_all.sh`，再跑 `test_agent.sh`。后者会调用付费模型。M4 发布没有为了回归而重跑完整基准。

已保存的基准可以离线重评，不会再请求模型：

```bash
cd backend
../venv/bin/python scripts/rescore_saved_benchmark.py
```

也可以单独执行：

```bash
cd backend
../venv/bin/pytest
../venv/bin/mypy app
../venv/bin/python scripts/check_provider.py
../venv/bin/python scripts/agent_benchmark.py
```

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/npm --prefix frontend test
./venv/bin/npm --prefix frontend run build
./venv/bin/npm --prefix frontend run lint
cd frontend && ../venv/bin/npm exec -- playwright test --project=deterministic
```

## 假设与当前限制

- 开发机提供 Python 3.11。系统自带的 Python 3.9 不用于本项目。
- Node.js 通过 `nodeenv` 放进 `./venv`，版本固定为 26.14.0。
- 金额在接口和数据库中是整数港仙。界面把小数金额换成港仙后再提交。
- 转账必须通过转账接口成对修改或删除。普通交易接口会拒绝单独改动一条转账腿。
- 设置页可以修订账户期初余额和期初日期，也可以新增、编辑、停用和删除商户规则。删除前会要求确认。分类列表在设置页；自定义分类通过 `POST /categories` 创建。
- Transactions 页可以导入 CSV。预览不入账。非法行默认排除，不会挡住其他有效行。疑似转账必须排除后，再用转账表单手工记账。
- `POST /api/v1/demo/initialize` 的请求体是 `{"confirm": true}`。账本已有交易时返回 409，不会清空数据。演示流水按当前香港日期生成最近四个已结束自然月，种子是 2026。
- 固定日期的合成文件是 `backend/data/demo_transactions.csv`，as-of 为 2026-12-01，种子 2026，共 239 条数据行，其中包含同月退款和跨月退款。脏数据样例是 `backend/data/demo_transactions_dirty.csv`。
- Dashboard 的收支来自所选月份，当前余额单独标明 as of 日期。环形图只画总支出。净支出可以是负数。
- 预算只绑定支出类别。已用金额不会低于 0，剩余金额可以为负。使用率显示接口返回的两位小数。预警状态按港仙整数比较，不按四舍五入后的百分比判断。
- 月份覆盖必须显式确认。只有已结束、且账户在整月开始前已经开户的月份可以确认。相关交易或期初变化会使确认失效。
- 储蓄目标的预留是记账保留，不会生成交易，也不会改变账户余额。创建时可以用 1–36 个月或明确截止日期。每月所需、完成百分比和逾期状态都由接口计算。
- 现金流预测使用最近三个已结束自然月里明确确认完整的月份，方法是 `historical_mean_v1`。没有合格月时不返回预测金额。1 或 2 个月会标成低可信度。
- 储蓄模拟不保存。支出削减按类别 ID 提交，不能超过该类别的历史净支出上限。多个进行中目标共用一份月储蓄能力。
- 上传的 CSV 原文不会保存。提交、取消或过期后会删除原始单元格 JSON，保留解析后的金额、日期、描述和不可变提交摘要。
- 本地 `backend/data/finpilot.db` 被 Git 忽略。不要把真实流水放进仓库。
- AI 顾问使用服务端的 `FINPILOT_LLM_API_KEY`。默认提供商是 DeepSeek Chat Completions，默认模型名是 `deepseek-flash`，思考模式默认关闭。聊天不是流式的。证据卡上的金额来自工具结果。没有密钥时，财务页面仍可用，顾问输入框禁用，`POST /api/v1/agent/chat` 返回 503。
- 早前沙箱里的 API 进程在工具调用之前就被代理拒绝，聊天返回 503。提供商协议本身不需要改：`https://api.deepseek.com/chat/completions`、模型 `deepseek-flash`、请求显式关闭思考，工具结果使用 `role=tool` 和原来的 `tool_call_id`。诊断脚本已确认原生工具调用。
- 真实模型基准使用固定的合成账本和临时数据库。50 道题的预期金额写在 `backend/data/agent_benchmark.json`。原始报告在 `backend/data/evaluation/initial/` 和 `backend/data/evaluation/post-fix/`。离线重评在 `initial-rescored/` 和 `post-fix-rescored/`。对照说明是 `backend/data/evaluation/comparison.md`。
- 50 题里，Q23–Q25 只做 mock 协议测试，Q22 是本地缺密钥检查。发给 `deepseek-flash` 的是 46 题。真实模型指标的分母不包含 Q22，也不把 mock 成绩算进准确率。
- 费用只报告已核对的 DeepSeek 高峰价未命中缓存上限，不是账单。初次运行估算上限 0.12108930 美元，评分修正后的另一次运行是 0.11714940 美元。两次的 `billed_cost_usd` 都是空的。
- 证据回退率按真实模型轮次计算。初次 20/49，第二次 19/49。回退表示最终回复被换成了确定性证据摘要；被替换掉的模型原文没有保存。
- 模型连接失败或没有成功的金额证据时，顾问不会显示“答案已替换为工具结果”。

留给后续里程碑：

- Q20「储蓄目标是否可行」仍是 needs_review。工具证据与夹具算术一致，但最终回复是证据摘要，不能自动判定语义是否正确。
- 初次运行的 Q49 第二轮把 Trip 目标说成 HK$20,000.00，证据是 HK$50,000.00。修订后的评分器判为失败。第二次运行的回复写对了 HK$50,000.00。
- 回退摘要在同时有日期和类别名时只显示日期区间。Q19 第二轮的 Dining 金额仍在结构化证据里。
- 转账编辑界面。
- 自定义分类创建界面。
- 操作系统原生文件选择框的手动验收。
- 导入性能基准。
- Starlette TestClient 的依赖警告。当前不为此升级依赖。
- M5 的完整端到端链路。M4 已有顾问、导入、缺密钥和移动视口的 Playwright。
