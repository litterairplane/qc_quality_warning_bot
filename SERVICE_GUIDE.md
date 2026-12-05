# 催收质检日报服务使用文档

## 1. 服务说明

项目目录：

```text
/path/to/qc_quality_warning_bot
```

服务使用 macOS `launchd` 定时调度。它不是全天常驻进程，而是：

1. 周一至周五 10:02 被系统唤醒；
2. 从本机浏览器读取最新质检系统 Cookie；
3. 拉取近三日数据并生成 Markdown 与 Excel；
4. 向企业微信群发送 Markdown 摘要和 Excel 附件；
5. 成功推送后清理超过 5 个自然日的项目报告；
6. 执行完成后退出，继续等待下一次调度。

LaunchAgent 标签：

```text
com.yingzt.qc-quality-warning
```

## 2. 如何判断服务状态

执行：

```bash
launchctl print gui/$(id -u)/com.yingzt.qc-quality-warning
```

常见结果：

- 输出中有 `state = not running`：服务已加载，当前正在等待下一次定时触发，属于正常状态。
- 输出中有 `state = running`：日报脚本正在执行。
- 提示 `Could not find service`：服务未加载，定时任务当前已停止。
- `last exit code = 0`：上一次由定时器触发的任务执行成功。
- `last exit code` 非 0：上一次定时任务失败，需要查看日志。

检查是否已启用：

```bash
launchctl print-disabled gui/$(id -u) | grep com.yingzt.qc-quality-warning
```

显示 `enabled` 代表允许系统按计划触发。

## 3. 启动或恢复定时服务

服务停止后，执行：

```bash
launchctl enable gui/$(id -u)/com.yingzt.qc-quality-warning
launchctl bootstrap gui/$(id -u) /Users/chuangchuang.wang/Library/LaunchAgents/com.yingzt.qc-quality-warning.plist
```

然后使用状态命令确认服务存在。若 `bootstrap` 提示服务已经加载，说明服务原本就已启动，不需要重复处理。

## 4. 暂停或关闭定时服务

执行：

```bash
launchctl bootout gui/$(id -u) /Users/chuangchuang.wang/Library/LaunchAgents/com.yingzt.qc-quality-warning.plist
```

该命令会停止当前任务（如果正在运行），并取消后续定时触发。项目、历史报告和配置文件不会被删除，后续可按上一节恢复。

## 5. 立即手动执行

### 直接执行并推送到群

```bash
cd /path/to/qc_quality_warning_bot
.venv/bin/python run_daily.py
```

命令在前台运行，完成后会直接看到生成和推送结果。

### 通过定时服务立即触发

```bash
launchctl kickstart -k gui/$(id -u)/com.yingzt.qc-quality-warning
```

该命令会在后台执行正式流程并推送到群，可通过日志查看进度。

### 只生成文件，不推送

```bash
cd /path/to/qc_quality_warning_bot
.venv/bin/python run_daily.py --no-send --verify
```

该模式会额外渲染 Excel 工作表预览，适合修改代码或规则后验证。

## 6. 查看日志

持续查看主日志：

```bash
tail -f /path/to/qc_quality_warning_bot/logs/qc_warning.log
```

查看最近 200 行：

```bash
tail -n 200 /path/to/qc_quality_warning_bot/logs/qc_warning.log
```

查看 launchd 输出：

```bash
tail -n 200 /path/to/qc_quality_warning_bot/logs/launchd.stdout.log
tail -n 200 /path/to/qc_quality_warning_bot/logs/launchd.stderr.log
```

主日志按 5 MB 自动轮转，最多保留 5 份历史日志。

## 7. 报告和运行结果

每次报告保存在：

```text
outputs/YYYY-MM-DD/
```

目录中主要包含：

- `qc_quality_warning_*.md`：完整 Markdown 报告；
- `brief_message.md`：实际发送到群里的消息；
- `qc_quality_warning_*.xlsx`：完整 Excel 表格；
- `success.json`：运行结果，`sent` 表示已经推送，`generated` 表示只生成未推送；
- `preview/`：仅在 `--verify` 模式下生成的工作表预览。

成功推送后，仅清理本项目 `outputs` 下超过 5 个自然日、且名称严格为 `YYYY-MM-DD` 的目录，不会清理项目外文件。

## 8. 运行条件

定时执行需要同时满足：

- Mac 已开机，当前用户处于登录状态；
- Edge 或 Chrome 已登录质检系统；
- 公司网络或 VPN 可以访问质检系统；
- 网络可以连接企业微信机器人服务。

脚本每次都会重新读取浏览器 Cookie，因此 Cookie 更新后通常不需要修改代码。若 Cookie 失效，只需在浏览器重新登录质检系统。

若 Mac 在 10:02 处于睡眠状态，系统通常会在唤醒后补触发；若 Mac 关机或用户未登录，则当天任务可能不会执行。

## 9. 主要配置位置

- `.env`：机器人凭据、运行路径、超时时间和保留天数；
- `state/chatid.txt`：目标企业微信群 ID；
- `src/qc_quality_warning_report.py`：质检项、阈值和统计逻辑；
- `launchd/com.yingzt.qc-quality-warning.plist`：项目内定时任务模板；
- `~/Library/LaunchAgents/com.yingzt.qc-quality-warning.plist`：系统当前使用的定时配置。

当前主要规则位于正式报告脚本顶部：

```python
EXCLUDED_SESSION = "启帆商调"
ANOMALY_THRESHOLD = 5
ACCURACY_THRESHOLD = 0.60
MIN_REVIEWED_FOR_ALERT = 3
```

修改规则后，建议先执行 `--no-send --verify`，确认报表无误后再恢复正式运行。

## 10. 修改执行时间

修改项目内 plist 的 `Hour` 和 `Minute` 后，重新安装并加载：

```bash
launchctl bootout gui/$(id -u) /Users/chuangchuang.wang/Library/LaunchAgents/com.yingzt.qc-quality-warning.plist
install -m 644 /path/to/qc_quality_warning_bot/launchd/com.yingzt.qc-quality-warning.plist /Users/chuangchuang.wang/Library/LaunchAgents/com.yingzt.qc-quality-warning.plist
launchctl bootstrap gui/$(id -u) /Users/chuangchuang.wang/Library/LaunchAgents/com.yingzt.qc-quality-warning.plist
launchctl enable gui/$(id -u)/com.yingzt.qc-quality-warning
```

目前的“工作日”定义为周一至周五，不自动识别中国法定节假日或调休。

## 11. 常见故障排查

### 浏览器 Cookie 读取失败或接口返回未登录

在 Edge 或 Chrome 中重新登录质检系统，然后手动执行一次验证命令。

### 提示已有任务正在运行

脚本带有运行锁，防止重复推送。先检查：

```bash
ps aux | grep '[r]un_daily.py\|[q]c_quality_warning_report.py'
```

若确有任务正在运行，等待其完成，不要重复触发。

### 报告生成成功但群里没有文件

检查 `logs/qc_warning.log` 中的“企微推送”记录，并确认 `.env` 中的机器人配置和 `state/chatid.txt` 未被修改。

### 定时任务没有执行

依次检查：

1. `launchctl print` 是否能找到服务；
2. 服务是否为 `enabled`；
3. Mac 在执行时间是否开机并已登录；
4. `launchd.stderr.log` 和 `qc_warning.log` 是否有报错；
5. 浏览器登录、公司网络或 VPN 是否正常。

任务失败时，程序会尝试向群里发送失败通知；如果企业微信连接本身也不可用，则只能在本地日志中查看错误。

## 12. 安全注意事项

`.env` 包含机器人密钥，`state/chatid.txt` 包含群 ID，两者权限均限制为当前用户读取。不要把这两个文件上传到代码仓库或发送给其他人。机器人 Secret 更新后，需要同步更新 `.env` 才能继续推送。
