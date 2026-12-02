# 演示步骤

时钟可以保持真实的香港日期。演示数据用 `POST /api/v1/demo/initialize`，请求体 `{"confirm": true}`。账本已有交易时它返回 409，不会清空 `backend/data/finpilot.db`。

1. 打开 `http://127.0.0.1:5173`，确认页头显示 API is reachable。
2. 在 Settings 初始化演示数据，或导入 `backend/data/demo_transactions.csv`。文件通过页面文件输入进入向导。预览时交易列表不变，提交后才入账。
3. 打开 Dashboard。收支属于所选月份，当前余额单独标出 as of 日期。
4. 设一个餐饮预算，并创建一个 6 个月的储蓄目标。指出预留不产生交易。
5. 打开 AI Advisor，问当前余额或上个月的净支出。指出金额来自证据卡。
6. 把一笔支出改成另一个金额，回到 Dashboard，看月份数字跟着变。
7. 在 Transactions 编辑一笔转账，说明两条腿一起更新，账户不能改。
8. 停掉模型密钥后刷新顾问页。输入框禁用，Dashboard 仍能打开。

不要使用真实银行流水。不要声称预测是机器学习，也不要声称证据校验能消除幻觉。
