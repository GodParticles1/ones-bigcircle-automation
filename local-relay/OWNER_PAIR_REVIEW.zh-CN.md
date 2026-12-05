# 项目所有者本机配对审阅候选

公开审阅分支以 `b857d2d3a84d99117db14722b65b26c2f887d68a` 为基线。本机预览、确认和回执可独立运行，确认后停在 `BLOCKED_NO_TRUSTED_ISSUER`。

预览将三字段公开配对回执和指定单票、单字段、项目、账号绑定放进一份快照，默认 15 分钟，上限 30 分钟。账号和处理人稳定 ID 必须相等。范围是提交给本机审阅的输入，仍须由可信签发组件核对。确认需再次提供同一输入和预览显示的完整请求 ID。重复确认和重开均返回原回执。到期后需要新的预览和确认。

```powershell
python -B local-relay/owner_pair_review.py --state-dir <隔离状态目录> preview --pair-receipt <三字段公开回执> --binding <单票范围文件>
python -B local-relay/owner_pair_review.py --state-dir <隔离状态目录> confirm --pair-receipt <三字段公开回执> --binding <单票范围文件> --confirm-request <预览的请求ID>
python -B local-relay/owner_pair_review.py --state-dir <隔离状态目录> status --request-id <预览的请求ID>
```

范围文件的字段为 `onesOrigin`、`accountUuid`、`assigneeUuid`、`displayId`、`taskUuid`、`fieldId`、`teamUuid`、`projectUuid`、`issueTypeUuid` 和 `assigneeDepartmentUuid`。公开回执字段与插件现有导出一致。`confirm` 退出码 2 表示授权仍被阻断或请求到期。退出码 1 表示输入不符或本机状态错误。`status` 以只读模式重开回执数据库。

候选仅供隔离验证。受信接线需要安装侧证明本机批准人是项目所有者，签发组件再核对当前浏览器实例和实际账号、处理人与目标范围。企业 ONES 继续按该账号已有权限读取。正式写入单独遵守现行发布门禁。

```powershell
python -B local-relay/tests/test_owner_pair_review.py
```

隔离签发和验签增量保存在 [合成签名验收补丁](tests/fixtures/owner-pair-signed-loopback.patch)。公开基线的 Relay 缺少配对 `ReadGrant`、配对心跳和领取处理器。补丁的验收父树为 `8ef38a9b012bb59b4368ccdc8a6218300058ebbc`。经另行授权且具备同一父树时，从仓库根目录执行 `git apply --unidiff-zero local-relay/tests/fixtures/owner-pair-signed-loopback.patch`，然后运行 `local-relay/tests/test_signed_owner_pair.py`。签名测试在临时目录和回环端口自行生成测试密钥。公开分支的测试确认现版 Relay 不接受本机确认回执作为任务，同时保留现用构建入口和打包清单。

## 隔离 Relay 心跳复测

在已有 `cryptography` 的 Python 环境，从仓库根目录运行下列命令。测试生成临时签名密钥，在随机回环端口启动 Relay 子进程，并通过真实 HTTP 提交已确认申请。验签后仍须匹配本机确认记录、有效期、构建和浏览器实例、Relay 受众、原工单和字段。请求失败时只返回错误码。

```powershell
python -B local-relay/tests/test_owner_pair_heartbeat.py
```

重送及继承同一状态的 Relay 重启都会返回首个回执及其 `acceptedAt`，有效期届满则拒绝。回执证明申请曾获验证，不代表插件当前在线或 ONES 已读。隔离入口没有任务入口，正式安装包仅沿用现有生产文件清单。

## 隔离 MV3 弹窗验收

用现有 Playwright Chromium 和安装了 `cryptography` 的 Python 在仓库根目录运行 `node browser-bridge/tests/owner_pair_browser_test.cjs`。已有独立工具目录可通过 `NODE_PATH` 和 `PLAYWRIGHT_BROWSERS_PATH` 指定，Python 可通过 `ONES_TEST_PYTHON` 指定。

测试启动两个临时浏览器配置。对照配置声明可选合成站点权限；验收配置预授同一合成站点权限。真实弹窗点击预览和确认后，MV3 worker 用临时令牌联系本机测试签发器，并向回环 Relay 提交签名信封。弹窗显示单票、单字段、到期时间，并等待 60 秒授权实际过期。确认数、Relay 回执数、任务数应分别为 1、1、0。两个配置的轮询和写入保持关闭，测试模块及测试密钥均在正式包清单之外。
