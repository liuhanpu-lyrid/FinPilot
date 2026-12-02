# API

交互式契约是运行中的 FastAPI：`http://127.0.0.1:8000/docs`。机器可读版本是 [openapi.json](openapi.json)，由应用的 OpenAPI 模式导出。

所有业务路径都在 `/api/v1` 下。`GET /health` 在版本前缀之外。金额字段使用整数港仙，后缀是 `_cents`。错误体是 `{ "error": { "code", "message", "details" } }`。

聊天请求 `POST /api/v1/agent/chat` 只有 `session_id` 和 `message`。它不能选择对照实验的 A/B/C/D，也不能传入 `grounding`。`grounding="passthrough"` 只存在于评测脚本。

响应里的 `evidence` 是工具结果。`fallback_reason` 说明确定性摘要为什么替换了模型措辞。生产响应里的 `model_reply` 是 null。隔离评测设置 `FINPILOT_EVAL_CAPTURE=1` 时，临时库才保存脱敏后的模型原文。回退摘要和模型原文是两份文本。

没有密钥时，财务接口继续返回数据，聊天返回 503。

路由分组如下，字段以 [openapi.json](openapi.json) 为准：

- 健康检查：`GET /health`
- 设置与演示：`GET /api/v1/settings`，`POST /api/v1/demo/initialize`
- 账户、分类、规则：`/api/v1/accounts`，`/api/v1/categories`，`/api/v1/merchant-rules`
- 导入：`/api/v1/imports/inspect`，`/api/v1/imports/preview`，以及批次读取、行修订、`revalidate`、`commit`、`cancel`
- 交易与转账：`/api/v1/transactions`，`/api/v1/transfers`
- 覆盖、预算、目标：`/api/v1/coverage`，`/api/v1/budgets`，`/api/v1/goals`，`/api/v1/goals/simulate`
- 分析：`/api/v1/dashboard/overview`，`/api/v1/analytics/spending`，`/api/v1/analytics/trends`，`/api/v1/forecasts/cashflow`
- 顾问：`/api/v1/agent/sessions`，`/api/v1/agent/chat`，`/api/v1/agent/status`，`/api/v1/agent/traces/{trace_id}`

金额是整数港仙。顾问工具只读，不接收数据库会话。
