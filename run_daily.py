#!/usr/bin/env python3
"""生成催收质检日报，推送到企业微信群，并清理旧报告。"""

import argparse
import fcntl
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


PROJECT_DIR = Path(__file__).resolve().parent
SOURCE_SCRIPT = PROJECT_DIR / "src" / "qc_quality_warning_report.py"
OUTPUT_DIR = PROJECT_DIR / "outputs"
LOG_DIR = PROJECT_DIR / "logs"
STATE_DIR = PROJECT_DIR / "state"
LOCK_PATH = STATE_DIR / "run.lock"
ENV_PATH = PROJECT_DIR / ".env"
SENDER_SCRIPT = PROJECT_DIR / "sender" / "send_report.mjs"
TIMEZONE = ZoneInfo("Asia/Shanghai")
DATE_DIR_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def load_env_file(path):
    """加载简单 KEY=VALUE 配置，不覆盖已经存在的环境变量。"""
    if not path.exists():
        raise RuntimeError(f"缺少配置文件：{path}")
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def setup_logger():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("qc_quality_warning")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s",
        "%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        LOG_DIR / "qc_warning.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    return logger


def acquire_lock():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    handle = LOCK_PATH.open("a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise RuntimeError("已有日报任务正在运行，本次执行已跳过") from exc
    handle.seek(0)
    handle.truncate()
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def run_command(command, *, env, timeout, logger, label):
    logger.info("开始%s", label)
    result = subprocess.run(
        command,
        cwd=PROJECT_DIR,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.stdout.strip():
        logger.info("%s输出：\n%s", label, result.stdout.strip())
    if result.stderr.strip():
        logger.warning("%s错误输出：\n%s", label, result.stderr.strip())
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(
            f"{label}失败，退出码 {result.returncode}：{detail[-2000:]}"
        )
    logger.info("%s完成", label)


def newest_file(run_dir, pattern, started_at):
    candidates = [
        path for path in run_dir.glob(pattern)
        if path.is_file() and path.stat().st_mtime >= started_at - 2
    ]
    if not candidates:
        raise RuntimeError(f"未生成文件：{pattern}")
    return max(candidates, key=lambda path: path.stat().st_mtime)


def verify_output_path(path, run_dir):
    resolved = path.resolve()
    run_root = run_dir.resolve()
    if resolved.parent != run_root:
        raise RuntimeError(f"报告文件不在受管输出目录中：{resolved}")
    if not resolved.is_file() or resolved.stat().st_size == 0:
        raise RuntimeError(f"报告文件为空或不存在：{resolved}")
    return resolved


def build_brief_message(markdown_path, run_dir):
    raw = markdown_path.read_text(encoding="utf-8").strip()
    max_bytes = int(os.getenv("MARKDOWN_MAX_BYTES", "19000"))
    if len(raw.encode("utf-8")) <= max_bytes:
        brief = raw
    else:
        suffix = "\n\n> 群消息过长，已截断；完整明细见 Excel 附件。"
        suffix_bytes = len(suffix.encode("utf-8"))
        selected = []
        used = 0
        for line in raw.splitlines():
            encoded = (line + "\n").encode("utf-8")
            if used + len(encoded) + suffix_bytes > max_bytes:
                break
            selected.append(line)
            used += len(encoded)
        brief = "\n".join(selected).rstrip() + suffix

    brief_path = run_dir / "brief_message.md"
    brief_path.write_text(brief + "\n", encoding="utf-8")
    return brief_path


def send_report(markdown_path, attachments, logger):
    node_binary = os.getenv("NODE_BINARY", "/opt/homebrew/bin/node")
    timeout = int(os.getenv("SEND_TIMEOUT_SECONDS", "900"))
    command = [node_binary, str(SENDER_SCRIPT), str(markdown_path)]
    command.extend(str(path) for path in attachments)
    run_command(
        command,
        env=os.environ.copy(),
        timeout=timeout,
        logger=logger,
        label="企微推送",
    )


def write_failure_message(run_dir, error):
    message = (
        "# 催收质检日报执行失败\n\n"
        f"- 失败时间：{datetime.now(TIMEZONE).strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"- 原因：{str(error)[:800]}\n\n"
        "请检查本机日志、浏览器登录状态和网络连接。\n"
    )
    path = run_dir / "failure_message.md"
    path.write_text(message, encoding="utf-8")
    return path


def cleanup_old_reports(retention_days, logger):
    """只清理 outputs 下严格命名且超过保留期的日期目录。"""
    output_root = OUTPUT_DIR.resolve()
    cutoff_date = datetime.now(TIMEZONE).date() - timedelta(
        days=max(1, retention_days) - 1
    )
    for path in OUTPUT_DIR.iterdir():
        if path.is_symlink() or not path.is_dir():
            continue
        if not DATE_DIR_PATTERN.fullmatch(path.name):
            continue
        resolved = path.resolve()
        if resolved.parent != output_root:
            continue
        report_date = datetime.strptime(path.name, "%Y-%m-%d").date()
        if report_date >= cutoff_date:
            continue
        if resolved.parent != output_root:
            raise RuntimeError(f"拒绝清理非受管目录：{resolved}")
        shutil.rmtree(resolved)
        logger.info("已清理旧报告目录：%s", resolved)


def parse_args():
    parser = argparse.ArgumentParser(description="生成并推送催收质检日报")
    parser.add_argument("--scheduled", action="store_true", help="由launchd触发")
    parser.add_argument("--no-send", action="store_true", help="只生成，不推送")
    parser.add_argument("--verify", action="store_true", help="同时生成Excel预览图")
    return parser.parse_args()


def main():
    args = parse_args()
    load_env_file(ENV_PATH)
    logger = setup_logger()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock_handle = acquire_lock()

    now = datetime.now(TIMEZONE)
    run_dir = OUTPUT_DIR / now.strftime("%Y-%m-%d")
    run_dir.mkdir(parents=True, exist_ok=True)
    success_path = run_dir / "success.json"
    if success_path.exists():
        success_path.unlink()

    started_at = datetime.now().timestamp()
    logger.info(
        "日报任务开始，模式=%s，输出目录=%s",
        "scheduled" if args.scheduled else "manual",
        run_dir,
    )

    try:
        report_env = os.environ.copy()
        report_env["QC_OUTPUT_DIR"] = str(run_dir)
        report_env["QC_ARTIFACT_NODE"] = os.getenv(
            "ARTIFACT_NODE",
            "/usr/local/bin/node",
        )
        if args.verify:
            report_env["QC_EXCEL_VERIFY"] = "1"
            report_env["QC_EXCEL_PREVIEW_DIR"] = str(run_dir / "preview")

        report_python = os.getenv("REPORT_PYTHON", sys.executable)
        run_command(
            [report_python, str(SOURCE_SCRIPT)],
            env=report_env,
            timeout=int(os.getenv("REPORT_TIMEOUT_SECONDS", "2400")),
            logger=logger,
            label="报告生成",
        )

        markdown_path = verify_output_path(
            newest_file(run_dir, "qc_quality_warning_*.md", started_at),
            run_dir,
        )
        excel_path = verify_output_path(
            newest_file(run_dir, "qc_quality_warning_*.xlsx", started_at),
            run_dir,
        )
        if excel_path.stat().st_size > 50 * 1024 * 1024:
            raise RuntimeError(f"Excel超过企微约50MB上传上限：{excel_path}")

        brief_path = build_brief_message(markdown_path, run_dir)
        if not args.no_send:
            send_report(brief_path, [excel_path], logger)

        manifest = {
            "status": "generated" if args.no_send else "sent",
            "generated_at": datetime.now(TIMEZONE).isoformat(),
            "markdown": str(markdown_path),
            "brief_markdown": str(brief_path),
            "attachments": [str(excel_path)],
        }
        success_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        if not args.no_send:
            retention_days = max(1, int(os.getenv("KEEP_REPORT_DAYS", "5")))
            cleanup_old_reports(retention_days, logger)
        logger.info("日报任务成功完成")
        return 0
    except Exception as error:
        logger.exception("日报任务失败：%s", error)
        if not args.no_send:
            try:
                failure_path = write_failure_message(run_dir, error)
                send_report(failure_path, [], logger)
            except Exception as notify_error:
                logger.exception("失败通知也未能发送：%s", notify_error)
        return 1
    finally:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)
        lock_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
