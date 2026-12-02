# FinPilot AI

面向香港学生和初入职场用户的本地单用户港币账本。当前功能包括健康检查、账户基准、分类、交易、退款、成对转账的创建和编辑、CSV 预览导入、商户分类、Dashboard、分类预算、月份覆盖确认、储蓄目标、历史均值现金流预测、储蓄模拟，以及只读 AI 顾问。产品版本是 v1.0.0。`v0.5.0` 仍指向 M4。发布说明在 `docs/delivery/RELEASE_NOTES.md`。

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

本地性能和干净安装不进入默认测试命令。对照脚本默认不调用模型。带 `--execute` 和 `FINPILOT_EVAL_CONFIRM=1` 时才会付费，并且不超过 220 次请求和 1.00 美元：

```bash
./venv/bin/python backend/scripts/perf_local.py
./scripts/verify_clean_install.sh
./venv/bin/python backend/scripts/comparative_eval.py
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

## 版本与评价口径

v1.0.0 包含 M0 到 M5。开发基准和 holdout 是两套题，分数不能相加，也不能据此声称 FinPilot 优于全部分组。

50 题开发基准的历史结果在 `backend/data/evaluation/initial/`、`post-fix/`、`initial-rescored/` 和 `post-fix-rescored/`。24 题独立 holdout 只在 `backend/data/evaluation/holdout-comparative/`。阅读方式在 `docs/evaluation/COMPARATIVE.md`。

数值通过只表示预期的 `HK$` 文本出现。任务完成还看无依据金额、安全和适用的实体检查。工具选择通过只表示调用了允许的只读工具。D 组回退之后的最终回复是确定性摘要，不是模型原文。

`./scripts/test_all.sh` 不调用付费模型。真实提供商结果只有已保存的基准、这一次 holdout 对照，以及一次浏览器冒烟。费用数字是估算上限。`billed_cost_usd` 为空，不是账单。

## 假设与当前限制

- 开发机提供 Python 3.11。系统自带的 Python 3.9 不用于本项目。
- Node.js 通过 `nodeenv` 放进 `./venv`，版本固定为 26.14.0。
- 金额在接口和数据库中是整数港仙。界面把小数金额换成港仙后再提交。
- 转账必须通过转账接口成对修改或删除。Transactions 页可以编辑日期、金额和描述；两条账户在创建后不能改。普通交易接口会拒绝单独改动一条转账腿。
- 设置页可以修订账户期初余额和期初日期，也可以新增、编辑、停用和删除商户规则。删除前会打开页面内确认框。分类可以在设置页创建，名称 1–80 字，方向是 income 或 expense。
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
- CSV 自动测试使用页面文件输入。macOS 原生打开对话框不在 `./scripts/test_all.sh` 里。
- GitHub Actions 运行 `./scripts/test_all.sh`，不配置模型密钥。
- 证据对不上时，回复改成确定性摘要，并带 `fallback_reason`。联合储蓄缺口直接引用工具给出的整数。
- 24 题 holdout 已冻结，SHA-256 是 `cc182b083bf734aecad09580d37ccdc0edab624bbb2b620ce5981ccf740dec9b`。2026-12-02 的四组对照用了 126 次请求，估算上限 0.08933820 美元，`billed_cost_usd` 为空。说明在 `docs/evaluation/COMPARATIVE.md`。
- 真实模型基准使用固定的合成账本和临时数据库。50 道题的预期金额写在 `backend/data/agent_benchmark.json`。原始报告在 `backend/data/evaluation/initial/` 和 `backend/data/evaluation/post-fix/`。离线重评在 `initial-rescored/` 和 `post-fix-rescored/`。对照说明是 `backend/data/evaluation/comparison.md`。
- 50 题里，Q23–Q25 只做 mock 协议测试，Q22 是本地缺密钥检查。发给 `deepseek-flash` 的是 46 题。真实模型指标的分母不包含 Q22，也不把 mock 成绩算进准确率。
- 费用只报告已核对的 DeepSeek 高峰价未命中缓存上限，不是账单。初次运行估算上限 0.12108930 美元，评分修正后的另一次运行是 0.11714940 美元。两次的 `billed_cost_usd` 都是空的。
- 证据回退率按真实模型轮次计算。初次 20/49，第二次 19/49。回退表示最终回复被换成了确定性证据摘要；被替换掉的模型原文没有保存。
- 模型连接失败或没有成功的金额证据时，顾问不会显示“答案已替换为工具结果”。
- `FINPILOT_E2E_REAL=1` 的真实模型浏览器冒烟已于 2026-12-02 通过。它检查隔离账本上的余额、工具轨迹和未改账。

仍保留的限制：

- 历史 Q20 记录仍是 needs_review。新的确定性摘要会写出联合缺口；那次历史回复没有重跑。
- 初次运行的 Q49 第二轮把 Trip 目标说成 HK$20,000.00，证据是 HK$50,000.00。现在这种名称和金额错配会回退。
- 操作系统原生文件选择框没有自动验收。
- Starlette TestClient 的 `httpx2` 警告仍在。当前不为此升级依赖。
- 多轮实体一致、证据回退频率、数据不足时的回复质量，以及冻结题和未确认月份口径的差异，见 `docs/delivery/LIMITATIONS.md`。后续工作见 `docs/delivery/FUTURE_WORK.md`。
- 真实模型浏览器冒烟的精确请求数没有落盘，不能记成 0。
