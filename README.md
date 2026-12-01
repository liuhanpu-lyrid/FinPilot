# FinPilot AI

面向香港学生和初入职场用户的本地单用户港币账本。当前实现到 M1：健康检查、数据库迁移、账户基准、分类、交易、退款和成对转账。

界面语言是英文。业务时区是 `Asia/Hong_Kong`，货币是 HKD。没有模型密钥时，已实现的财务功能仍然可用。Dashboard、CSV 导入、预算、储蓄预测和 AI 顾问尚未实现。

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

前端在仓库根目录执行：

```bash
./venv/bin/npm --prefix frontend test
./venv/bin/npm --prefix frontend run build
./venv/bin/npm --prefix frontend run lint
```

## 假设与当前限制

- 开发机提供 Python 3.11。系统自带的 Python 3.9 不用于本项目。
- Node.js 通过 `nodeenv` 放进 `./venv`，版本固定为 26.14.0。
- 金额在接口和数据库中是整数港仙。界面把小数金额换成港仙后再提交。
- 转账必须通过转账接口成对修改或删除。普通交易接口会拒绝单独改动一条转账腿。
- 设置页可以修订账户期初余额和期初日期。分类可以在接口中新增；页面目前只列出分类。
- 本地 `backend/data/finpilot.db` 被 Git 忽略。不要把真实流水放进仓库。
