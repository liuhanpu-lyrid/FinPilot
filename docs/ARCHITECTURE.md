# 架构

FinPilot 是本地单用户应用。浏览器通过 FastAPI 访问财务服务，财务服务写入 SQLite。后续的 Agent 只能调用与 REST 相同的只读服务，不持有数据库会话。

```text
React UI -> FastAPI /api/v1 -> financial services -> SQLite
                         ^
                         |
               Agent orchestrator -> model provider
```

M0 只接通 `GET /health`、Alembic 基线和前端壳。业务表、统计和 Agent 按后续里程碑加入。金额将以整数港仙保存，业务日期使用 `Asia/Hong_Kong`。
