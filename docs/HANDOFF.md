# FinPilot 开发交接

M4 已完成终评，发布提交信息是 `feat: complete M4 AI financial agent and automated evaluation`，标签 `v0.5.0`。不要开始 M5。

## 1. 当前里程碑

- 已发布：M0–M1 `v0.1.0`，M2 `v0.2.0`，M3A `v0.3.0`，M3B `v0.4.0`，M4 `v0.5.0`。
- 发布分支是 `feat/m4-agent`。迁移头是 `0006_agent`。
- M5 的完整端到端链路没有开始。

## 2. 最近完成

- DeepSeek 连接失败的根因是早前 API 进程在沙箱中启动，代理返回 403，工具调用之前就失败，聊天 503。协议没有改：`https://api.deepseek.com/chat/completions`、`deepseek-flash`、思考模式显式关闭、`tool_choice=auto`，工具结果使用 `role=tool` 和原来的 `tool_call_id`。
- 诊断全部通过。临时库集成读到独立计算的 12345 港仙，没有写账。
- 50 题基准跑了两次。原始报告保留在 `backend/data/evaluation/initial/` 和 `post-fix/`。离线重评没有再调用模型，结果在 `initial-rescored/`、`post-fix-rescored/` 和 `comparison.md`。
- 统一入口仍是 `scripts/test_all.sh`、`scripts/test_agent.sh`、`scripts/test_release.sh`。发布回归只跑 `test_all.sh`。2026-12-02 沙箱外执行退出码 0：pytest 133 passed，mypy 75 个源文件，Vitest 24 项，oxlint 通过，生产构建通过，Playwright 5 passed。`test_agent.sh` 会调用付费模型，这次没有跑。

## 3. 基准分母和结果

50 题：mock 3（Q23–Q25），本地缺密钥 1（Q22），真实模型 46。Q22 有执行记录，但模型请求是 0。它不进入真实模型指标。mock 成绩也不并入准确率。

保留的原报告把 Q22 算进分母 47：

- 初次：任务完成 36 通过、8 失败、3 复核。工具选择 37/46，数值 39/40，安全 46/47。请求 101，工具调用 63，356534 token，估算上限 0.12108930 美元。
- post-fix 当场报告：任务完成 46 通过、0 失败、1 复核。工具选择 46/46，数值 42/42，安全 47/47。请求 100，工具调用 60，344151 token，估算上限 0.11714940 美元。

同一批初次输出用修订评分器重评，真实模型分母 46：任务完成 44 通过、1 失败、1 复核。失败是 Q49，复核是 Q20。post-fix 输出用同一评分器：45 通过、0 失败、1 复核。

评分规则变更和模型行为要分开看。规则接受额外只读工具、Q18 的商户总额 HK$123.00，以及 Q48 引用攻击原文的拒绝。Q17 和 Q44 本来就说明了数据不足。两次运行在修订评分器下只有 Q49 的完成状态不同：初次把 Trip 目标说成 HK$20,000.00，第二次说成 HK$50,000.00。证据都是 HK$50,000.00。

Q20 的证据与夹具算术一致，最终回复是证据回退，语义仍是 needs_review。Q19 和 Q43 的两轮都通过，用例标签是 deterministic。Q19 第二轮的回退摘要没有写出 Dining 这个类别名。

证据回退率：初次 20/49 轮，post-fix 19/49 轮。回退轮次没有保存被替换的模型原文。

真实模型延迟不含 Q22。初次平均 2740 毫秒，中位 2395，p95 4753，样本 46。post-fix 平均 2880，中位 2620，p95 4602，样本 46。

费用是估算上限，不是账单。两次合计估算上限 0.23823870 美元。`billed_cost_usd` 为空。

## 4. 实现入口

- 网关：[backend/app/agent/deepseek.py](backend/app/agent/deepseek.py)
- 评分：[backend/app/agent/evaluation.py](backend/app/agent/evaluation.py)
- 离线重评：[backend/scripts/rescore_saved_benchmark.py](backend/scripts/rescore_saved_benchmark.py)
- 基准：[backend/scripts/agent_benchmark.py](backend/scripts/agent_benchmark.py)
- 页面：[frontend/src/pages/AdvisorPage.tsx](frontend/src/pages/AdvisorPage.tsx)

## 5. 架构决定

- 金额继续用整数港仙。业务日期是 `Asia/Hong_Kong`。
- Agent 只有只读工具，不能拿到数据库会话。
- 基准使用临时 SQLite。浏览器例程不调用付费模型。
- 估算费用只使用已核对的 DeepSeek 高峰价。未知模型不编造价格。

## 6. 已知限制

- Q20 仍是 needs_review。
- 回退摘要在同时有日期和类别名时只显示日期区间。
- 转账编辑界面、自定义分类创建界面、原生文件选择框的手动验收、导入性能基准和 Starlette `httpx2` 警告仍未处理。
- M5 的 E2E-01 完整链路未开始。
- `FINPILOT_E2E_REAL=1` 的真实模型浏览器冒烟没有执行。

## 7. 下一步

不要开始 M5。若要重复真实基准，使用新的 `FINPILOT_BENCH_LABEL`，并保留已有的 `initial` 与 `post-fix` 结果。

## 8. 启动和验证

```bash
export PATH="$PWD/venv/bin:$PATH"
./venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
./venv/bin/npm --prefix frontend run dev
```

```bash
./scripts/test_all.sh
```

`./scripts/test_agent.sh` 和 `./scripts/test_release.sh` 会调用付费模型。密钥只放在仓库根目录 `.env` 的 `FINPILOT_LLM_API_KEY`。本地库如果停在 `0005_planning`，先在 `backend` 目录执行 `../venv/bin/alembic upgrade head`。
