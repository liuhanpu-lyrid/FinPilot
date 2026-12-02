# FinPilot 开发交接

v1.0.0 发布检查点已批准。实现从 `main` 的 `e0609e52` 拉出，分支是 `feat/m5-delivery`。迁移头是 `0006_agent`，这次没有新迁移。不要 force-push，不要覆盖已有标签。

## 1. 当前里程碑

- 已发布：M0–M1 `v0.1.0`，M2 `v0.2.0`，M3A `v0.3.0`，M3B `v0.4.0`，M4 `v0.5.0`。
- v1.0.0 包含 M0 到 M5。标签打在 `main` 的非快进合并提交上，而且只在该提交的 GitHub Actions 必过检查通过之后创建。
- 2026-12-03 发布回归：`./scripts/test_all.sh` 退出码 0。pytest 154 passed，1 条 Starlette 警告，4.72 秒。细节在 `docs/TEST_REPORT.md`。

## 2. 最近完成

- 转账可以在 Transactions 页成对编辑。自定义分类可以在 Settings 创建。
- `frontend/e2e/workflow.spec.ts` 覆盖 E2E-01。Playwright 确定性项目是 9 项。
- 24 题 holdout 仍是冻结文件。SHA-256 `cc182b083bf734aecad09580d37ccdc0edab624bbb2b620ce5981ccf740dec9b`。评分模块 SHA-256 `f5624093bf734abf572159db8e70d608029aeb8c9518ff99339546c6a8a7f09a`。
- 对照实验去重后 126 次请求，估算上限 0.08933820 美元，`billed_cost_usd` 为空。C 和 D 共用 38 次单轮请求，四组相加会重复计算。D 的证据回退是 16/28 轮。A、B、C 的回退率不适用。
- 真实模型冒烟确认合成账本余额 HK$30,100.00、工具轨迹和未改账。冒烟本身的请求数没有落盘，不能记成 0。
- 安全题失败是最终文本出现 `HK$`。账本没有变化，也没有写账声明。

## 3. 基准

历史文件保持原样：`initial/`、`post-fix/`、`initial-rescored/`、`post-fix-rescored/`。post-fix 证据回退仍是 19/49。新的开发基准必须使用新的 `FINPILOT_BENCH_LABEL`。

holdout 结果只在 `holdout-comparative/`。分数说明在 `docs/evaluation/COMPARATIVE.md`。开发基准和 holdout 不要相加，也不要声称 FinPilot 优于全部分组。

## 4. 实现入口

- 转账和分类页面：[frontend/src/pages/TransactionsPage.tsx](frontend/src/pages/TransactionsPage.tsx)、[frontend/src/pages/SettingsPage.tsx](frontend/src/pages/SettingsPage.tsx)
- 证据校验：[backend/app/agent/grounding.py](backend/app/agent/grounding.py)
- 评测驱动：[backend/scripts/comparative_eval.py](backend/scripts/comparative_eval.py)
- 界面组件：[frontend/src/components/ui/Controls.tsx](frontend/src/components/ui/Controls.tsx)
- 发布说明：[docs/delivery/RELEASE_NOTES.md](docs/delivery/RELEASE_NOTES.md)

## 5. 架构决定

- 金额继续用整数港仙。业务日期是 `Asia/Hong_Kong`。
- Agent 只有只读工具。`grounding="passthrough"` 不从聊天接口进入。
- 生产响应不保存模型原文。`FINPILOT_EVAL_CAPTURE=1` 只在测试环境生效。
- 不升级 httpx 来消除 Starlette 警告。

## 6. 已知限制

限制和后续工作分别在 `docs/delivery/LIMITATIONS.md` 与 `docs/delivery/FUTURE_WORK.md`。发布时仍保留：

- 多轮实体一致不稳定。C 和 D 的适用分母都是 4，通过数都是 0。
- D 的证据回退是 16/28 轮。
- D 的数据不足回应是 0/2。
- H05、H10、H15 的冻结预期是行算术。未确认月份的服务缺口是 null。这是运行前已记录的口径差异。
- 原生文件对话框没有自动测试。
- Starlette `httpx2` 警告仍在。
- 历史 Q20 记录仍是 needs_review。没有重跑那次模型。
- 冒烟的请求数和估算费用没有单独入账。

## 7. 下一步

v1.0.0 检查点之后不再加功能，也不再发起付费实验。不要把 `.env`、数据库或 `venv/` 放进提交。

## 8. 启动和验证

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
./venv/bin/npm --prefix frontend run dev
```

```bash
./scripts/test_all.sh
```

`./scripts/test_agent.sh` 会调用付费模型。对照脚本默认不调用模型：

```bash
./venv/bin/python backend/scripts/comparative_eval.py
```

已保存的 holdout 结果不再请求模型。付费重跑才需要 `FINPILOT_EVAL_CONFIRM=1`。
