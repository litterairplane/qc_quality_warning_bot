# 催收质检日报机器人

工作日每天 10:02 生成催收质检预警报告，将 Markdown 摘要和 Excel 附件推送到企业微信群。报告保存在 `outputs/YYYY-MM-DD/`，成功推送后只保留当天及向前 4 个自然日的数据。

完整的启动、暂停、手动执行和故障排查说明见 [SERVICE_GUIDE.md](SERVICE_GUIDE.md)。

## 手动执行

```bash
cd /path/to/qc_quality_warning_bot
.venv/bin/python run_daily.py
```

仅生成并验证，不推送：

```bash
.venv/bin/python run_daily.py --no-send --verify
```

## 定时任务

LaunchAgent 标签：`com.yingzt.qc-quality-warning`

查看状态：

```bash
launchctl print gui/$(id -u)/com.yingzt.qc-quality-warning
```

手动触发同一定时入口：

```bash
launchctl kickstart -k gui/$(id -u)/com.yingzt.qc-quality-warning
```

## 文件说明

- `src/qc_quality_warning_report.py`：正式质检统计脚本。
- `run_daily.py`：运行锁、报告生成、推送、失败通知和清理。
- `sender/send_report.mjs`：企微一次性长连接发送器。
- `outputs/`：按报告日保存 Markdown、Excel和运行清单。
- `logs/qc_warning.log`：主运行日志，5MB轮转并保留5份。
- `state/chatid.txt`：目标群ID。

## 运行条件

- Mac处于开机和用户登录状态。
- Edge或Chrome中质检系统登录有效。
- 公司网络或VPN可访问质检系统和企业微信长连接。
- `.env` 和 `state/chatid.txt` 均为本机敏感配置，不应提交或分享。
