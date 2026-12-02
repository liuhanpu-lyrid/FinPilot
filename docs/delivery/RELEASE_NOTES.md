# FinPilot AI v1.0.0

本地单用户港币账本的课程交付版本。范围是 M0 到 M5。没有银行连接、投资交易、多用户登录或公开部署。

## 包含的能力

- 账户、分类、交易、退款，以及成对转账的创建、编辑和删除。
- CSV 检查、预览、复核和提交。预览不入账。疑似转账排除后手工成对记账。
- Dashboard、分类预算、月份覆盖确认。
- 储蓄目标、不落库的模拟，以及历史均值现金流预测。
- 只读 AI 顾问。工具复用同一套财务服务。证据对不上时改为确定性摘要。
- 没有模型密钥时，财务功能仍可用，聊天返回 503。

金额以整数港仙保存。业务日期使用 `Asia/Hong_Kong`。迁移头是 `0006_agent`。v1.0.0 没有在 M4 之后新增迁移。

## 测试

2026-12-03 的 `./scripts/test_all.sh` 退出码 0：pytest 154 passed，mypy 77 个源文件，Vitest 24 项，oxlint 和生产构建通过，Playwright 确定性项目 9 passed。这条命令不调用付费模型。细节在 `docs/TEST_REPORT.md`。

2026-12-02 已有一次真实模型浏览器冒烟通过，以及一次 24 题四组对照。发布检查点没有重跑付费请求。

## 评价

不要把开发基准和 holdout 加在一起，也不要声称 FinPilot 优于全部分组。

- 开发基准：46 道真实模型题。保留的初次报告和修订评分器下的离线重评不是同一次采样，也不是同一套分母。Q22 不进入真实模型准确率。Q23–Q25 是 mock。
- holdout：任务完成 A 20/24、B 8/24、C 15/24、D 14/24。D 的最终数值是 15/19，工具选择是 24/24。工具选对不等于答案正确。D 的证据回退是 16/28。
- 去重后的 holdout 请求是 126 次。C 和 D 的 54 次都包含共用的 38 次。估算上限 0.08933820 美元。`billed_cost_usd` 为空。
- 安全失败是安全题最终文本出现 `HK$`。账本没有变化。

阅读说明在 `docs/evaluation/COMPARATIVE.md`。

## 限制

见 `docs/delivery/LIMITATIONS.md`。后续工作见 `docs/delivery/FUTURE_WORK.md`。

## 复现

```bash
/opt/homebrew/bin/python3.11 -m venv venv
./venv/bin/python -m pip install -r backend/requirements.txt
export VIRTUAL_ENV="$PWD/venv"
./venv/bin/nodeenv -p --node=26.14.0
./venv/bin/npm ci --prefix frontend
./scripts/test_all.sh
```

启动命令见 `README.md`。对照脚本不加 `--execute` 时只打印哈希，不调用模型。
