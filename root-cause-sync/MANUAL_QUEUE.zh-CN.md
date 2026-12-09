# ONES 本人手动队列

## 打开队列

1. 在现有 Excel 工作台用「选取原版 XLSX 全量底账」生成本机 `history-reconciliation.json`。使用该账号已获准的本机本人盘点和字段只读回执。Excel 记录只提供精确外部编号和拟写来源。
2. 在解包目录运行 `manual_queue.py`。以下地址和目录都是占位示例。详情模板来自本次已核准的正常工单详情地址，只把末尾的实际工单号换成 `{ticket}`。有待核历史时，带上原来的 `--operation-ledger` 或 `--native-journal`，以便在新预览中继续显示待核。

   ```powershell
   python -B root-cause-sync/manual_queue.py --excel-preview .\history-reconciliation.json --field-receipts .\field-receipts.json --self-grant .\self-grant.json --self-job .\self-job.json --ones-detail-template 'https://ones.example.invalid/project/#/team/TEAM/project/PROJ/issue/{ticket}' --output .\manual-queue.html
   ```

3. 在普通浏览器打开生成的 HTML，选择已核对的本人账号。点击行内 **打开 ONES 正规详情**。在同一独立详情上，通过获准的 Bridge 候选填写该工单号，展开本人预览区，点 **读取手动队列回执**。把显示的 JSON 粘贴回该行，点 **核对原值**。合成页面可用测试回执查看交互。

## 如何处理

- 已有值默认保留。确有覆盖需要时逐字段勾选后复制，随后由本人在 ONES 再核对并自行保存。来源待补、匹配不唯一、原值变化、旧结果待核均先停在预览。
- 队列对比回执中的本人、处理人、工单、字段、详情地址和原值摘要。回执有效期五分钟。已观察到的原值变化会在当前标签保留失效标记。生成下一份预览时沿用原操作记录；新同值不结清旧待核。
- 队列和回执仅留 QT。页面生成、选人、打开详情、复核和复制都不会发送写任务。用原生页面独立重开来核对人工保存结果。插件配对、正式 Writer 和后台 #111 遵循原控制流程。

截图与浏览器回执来自隔离合成数据。现役 Bridge 未安装这份候选，真实工单入口应使用本项目已经核准的详情地址和标准只读配置。
