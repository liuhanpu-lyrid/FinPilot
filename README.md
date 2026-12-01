# FinPilot AI

面向香港学生和初入职场用户的本地单用户港币账本。当前发布到 M3B：健康检查、账户基准、分类、交易、退款、成对转账、CSV 预览导入、商户分类、Dashboard、分类预算、月份覆盖确认、储蓄目标、历史均值现金流预测和储蓄模拟。下一里程碑是只读 AI 顾问。

界面语言是英文。业务时区是 `Asia/Hong_Kong`，货币是 HKD。没有模型密钥时，已实现的财务功能仍然可用。AI 顾问尚未实现。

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

后端测试、类型检查和迁移在 `backend` 目录执行：

```bash
cd backend
../venv/bin/pytest
../venv/bin/mypy app
../venv/bin/alembic upgrade head
```

前端在仓库根目录执行。`./venv/bin/npm` 通过 `env node` 查找 Node.js，因此先把 `./venv/bin` 放进 `PATH`：

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/npm --prefix frontend test
./venv/bin/npm --prefix frontend run build
./venv/bin/npm --prefix frontend run lint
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

留给后续里程碑：

- 转账编辑界面。
- 自定义分类创建界面。
- 操作系统原生文件选择框的手动验收。
- 导入性能基准。
- Starlette TestClient 的依赖警告。当前不为此升级依赖。
- AI 顾问。
