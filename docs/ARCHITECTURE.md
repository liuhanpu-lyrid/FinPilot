# 架构

FinPilot 是本地单用户应用。浏览器通过 FastAPI 访问财务服务，财务服务写入 SQLite。AI Advisor 的编排器调用可配置的模型网关，工具执行再短时打开数据库并调用与 REST 相同的只读财务服务。编排器不持有数据库会话，模型也拿不到数据库连接。

```text
React UI -> FastAPI /api/v1 -> financial services -> SQLite
                |
                +-> Agent orchestrator -> DeepSeek-compatible chat completions
                         |
                         +-> read-only tool registry -> same financial services
```

金额以整数港仙保存，业务日期使用 `Asia/Hong_Kong`。聊天默认不流式返回。没有模型密钥时，财务接口仍可用，`/api/v1/agent/chat` 返回 503。

证据校验在编排器拿到模型正文之后进行。金额必须来自本轮工具证据。目标或类别名称和金额必须成对。对不上时，最终回复改成确定性摘要，并记下原因码。生产接口不返回模型原文。隔离评测在 `FINPILOT_ENV=test` 且 `FINPILOT_EVAL_CAPTURE=1` 时，才把脱敏后的模型原文放进临时库的回复 JSON。

四组对照只存在于 `backend/scripts/comparative_eval.py` 和 `run_turn(..., grounding="passthrough")` 这个评测参数。`POST /api/v1/agent/chat` 的请求体只有 `session_id` 和 `message`。

```text
Holdout JSON -> comparative script
   |-- A  question only
   |-- B  question plus synthetic ledger JSON
   |-- C  read-only tools, grounding passthrough
   |-- D  read-only tools, evidence validation, deterministic fallback
```

OpenAPI 文档在 `docs/openapi.json`。迁移头是 `0006_agent`。
