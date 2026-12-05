# ONES 历史工作台连接页 · 源码审阅

这是面向独立审阅的历史工作台。它基于已公开的只读工作台源码，并保留日常与测试角色、独立回环配置、显式检查、脱敏导出和原浏览器配对指引。

需要带 Tk 的 Python 3.12+ 与 openpyxl。Windows 的实际连接检查需要 PowerShell 7。可先从干净检出运行：

```sh
python scripts/build-history-connection-review.py --output history-connection-review
python history-connection-review/run_history.py --test
pwsh -NoProfile -File history-connection-review/history-workbench/windows-agent/tests/test_connection_report.ps1
```

使用 `python history-connection-review/run_history.py` 启动。选择“Relay 连接与配对”，先保存当前角色，再选择对应 Relay 安装目录。诊断只读本机健康与状态，正式只读配对提示仍指向原授权流程。

本审阅范围为连接页和已公开的只读工作台。构建仅使用本检出中的源码与显式清单，合成测试不连接现役端口。

## 待补齐

先预览并确认导入到本地账本，再打开“待补齐”。可按备注为空、根因或处理办法未明确、编号待核或冲突、来源冲突、来源已有内容和人工草稿筛选。每条记录保留原表、行和备注。

补录时保存人工草稿，再点“重新对账预览草稿”。草稿按原始观察保存，原件和账本继续保留。已有来源内容与工单现值是分别核对的项目。工单身份和现值未核准时，这一页只显示本地预览。
