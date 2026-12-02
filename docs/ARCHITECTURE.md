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
