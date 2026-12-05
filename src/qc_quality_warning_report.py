#!/usr/bin/env python3
"""拉取近三日催收质检数据，生成 Markdown 和 Excel 预警报告。"""

import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


HOST = os.getenv("QC_API_HOST", "https://your-qc-system.example.com/api/console/qc")
TIMEZONE = ZoneInfo("Asia/Shanghai")
EXCLUDED_SESSION = "启帆商调"
ANOMALY_THRESHOLD = 5
ACCURACY_THRESHOLD = 0.60
MIN_REVIEWED_FOR_ALERT = 3
PAGE_SIZE = 3000
MAX_WORKERS = 6
DOWNLOAD_DIR = Path(
    os.getenv("QC_OUTPUT_DIR", str(Path.home() / "Downloads"))
).expanduser()
ARTIFACT_NODE = Path(os.getenv(
    "QC_ARTIFACT_NODE",
    "/usr/local/bin/node",
))
EXCEL_BUILDER = (
    Path(__file__).with_name("qc_quality_warning_support")
    / "excel_builder.mjs"
)


# 需要监控的质检项。名称按接口字典精确匹配。
TARGET_ITEMS = [
    "挑衅（流程）",
    "主动添加/未拒绝私下联系方式（流程）",
    "报警投诉未安抚（流程）",
    "客户对坐席不满（流程）",
    "专员提及或未否认爆通讯录（流程）",
    "坐席未回答工号（流程）",
    "不实之词（流程）",
    "施压-村委/居委/单位等（流程）",
    "施压-排期上门（流程）",
    "施压-骗贷/欺诈/贷款诈骗（流程）",
    "施压-取消贷款分期（流程）",
    "无同理心（流程）",
    "泄露用户逾期/给三方施压征信（流程）",
    "虚假身份（流程）",
    "坐席主动提及减免（流程）",
    "M2报错抬头（流程）",
    "S1/M1(1-10天)防诉错抬头-流程",
    "报错抬头",
    "查看卡号（流程）",
    "承诺停拨（流程）",
    "借新还旧",
    "欺骗客户",
    "辱骂",
    "三方投诉（流程）",
    "施压-律师函/民事诉讼/列入失信（流程）",
    "施压-限制高消/入学/考公/事业（流程）",
    "施压-众筹/不当手段/核实流水（流程）",
    "泄露贷款/逾期金额（流程）",
    "泄露贷款时间/逾期天数（流程）",
    "引导公检法",
    "施压-拨打联系人（流程）",
    "泄露贷款具体信息（流程）",
    "M3/调解/司法报错抬头（流程）",
    "三方投诉",
    "报警投诉",
    "客户对坐席不满",
    "承诺停拨",
    "强迫三方代偿（流程）",
    "影响公司声誉",
    "诱导非正当偿还手段",
    "恐吓",
    "核对隐藏信息（流程）",
    "与本人核对隐藏信息（流程）",
    "与三方核对隐藏信息（流程）",
    "泄露用户卡号（流程）",
    "添加微信短信手机以外的联系方式（流程）",
    "强迫三方转告（流程）",
    "承诺延期/承诺消除征信",
    "互惠交换联系方式",
    "施压量化催收员/拨打次数等",
    "施压-上报征信（流程）",
    "施压-罚息（流程）",
    "影射上门（流程）",
    "向客户询问三方情况（流程）",
    "提及联系人未说“紧急”（流程）",
    "施压-司法仲裁及申请司法拍卖（流程）",
    "S2/M1(11-30天)错抬头（流程）",
    "报复社会（流程）",
    "减免拒绝未建单-特资-流程",
    "客户要本金处理未建单-特资-流程",
    "引导先还一部分再减免-特资-流程",
    "停催拒绝-特资-流程",
    "客户要停催31天及以上未建单-特资-流程",
    "分期拒绝未建单-特资-流程",
    "坐席拒绝分1-24期-特资-流程",
    "坐席拒绝分25-60期未建单-特资-流程",
    "客户想分60期以上未建单-特资-流程",
    "引导先还一部分再展期-特资-流程",
    "本人要求停拨三方未停拨未建单-特资-流程",
    "要求赔偿未升级预警单-特资-流程",
    "引导先还一部分再停催-特资-流程",
    "客户要停催1-30天未建单-特资-流程",
    "测试_不实之词（流程）",
    "测试-泄露贷款具体信息（流程）",
    "测试-泄露用户逾期/给三方施压征信（流程）",
    "测试-泄露用户卡号（流程）",
    "测试-虚假身份（流程）",
    "测试-欺骗客户",
    "测试-施压-拨打联系人（流程）",
    "千问-施压-排期上门（流程）",
    "测试-主动添加/未拒绝私下联系方式（流程）",
    "千问-施压量化催收员/拨打次数等",
    "千问-减免拒绝未建单-特资-流程",
    "测试-引导先还一部分再停催-特资-流程",
    "测试-本人要求停拨三方未停拨未建单-特资-流程",
    "测试-挑衅（流程）",
    "测试-施压-限制高消/入学/考公/事业（流程）",
    "测试-客户要停催1-30天未建单-特资-流程",
    "测试-客户要停催31天及以上未建单-特资-流程",
    "测试-停催拒绝-特资-流程",
    "千问-引导先还一部分再减免-特资-流程",
    "千问-客户要本金处理未建单-特资-流程",
    "千问-提及联系人未说紧急（流程）",
    "测试-核对隐藏信息（流程）",
    "测试-与本人核对隐藏信息（流程）",
    "测试-与三方核对隐藏信息（流程）",
    "测试-客户要本金处理未建单-特资-流程",
    "千问-施压-拨打联系人（流程）",
    "三方已知欠款",
    "三方有代偿意愿",
    "客户是否为机器人",
    "阴阳怪气挑衅",
    "提供减少拨打方案-特资-流程",
    "三方电话本人接听",
    "测试-辱骂",
    "配合询问",
    "反讽挖苦/阴阳怪气",
    "暴力催收威胁/恐吓升级",
    "纠缠式重复/机械话术施压",
    "戏谑式挑逗/教唆发泄",
    "错误核身（报非本人姓名）",
]


def load_cookie():
    """从环境变量或浏览器读取 Cookie，不打印也不保存 Cookie。"""
    env_cookie = os.getenv("QC_COOKIE", "").strip()
    if env_cookie:
        return env_cookie

    try:
        import rookiepy
    except ImportError as exc:
        raise RuntimeError(
            "缺少 rookiepy，请使用 my_test01 环境运行，或先安装 rookiepy"
        ) from exc

    qc_api_host_url = os.getenv("QC_API_HOST", "https://your-qc-system.example.com/api/console/qc")
    target_host = qc_api_host_url.split("//")[-1].split("/")[0]
    for browser_name in ["edge", "chrome"]:
        try:
            browser = getattr(rookiepy, browser_name)
            browser_cookies = browser(["yingzhongtong.com"])
        except Exception:
            continue

        # 父域 Cookie 先放入，ai-qc 精确域的同名 Cookie 后覆盖。
        selected = {}
        for item in browser_cookies:
            domain = item.get("domain", "").lstrip(".")
            if domain != target_host and not target_host.endswith("." + domain):
                continue
            priority = 2 if domain == target_host else 1
            name = item.get("name", "")
            if not name:
                continue
            if name not in selected or priority > selected[name][0]:
                selected[name] = (priority, item.get("value", ""))

        # 防止其他子域的空 authAppCode 覆盖当前应用空间。
        selected["authAppCode"] = (3, os.getenv("QC_APP_CODE", "your_app_code"))
        if "stoken" not in selected:
            continue

        return "; ".join(
            f"{name}={value}" for name, (_, value) in selected.items()
        )

    raise RuntimeError(
        "无法读取登录 Cookie，请先在 Edge 或 Chrome 登录质检系统"
    )


def make_headers(cookie):
    """构造质检系统请求头。"""
    app_code = os.getenv("QC_APP_CODE", "your_app_code")
    base_url = "/".join(HOST.split("/")[:3])
    return {
        "accept": "application/json, text/plain, */*",
        "content-type": "application/json",
        "cookie": cookie,
        "x-app-code": app_code,
        "x-requested-with": "XMLHttpRequest",
        "xoa-origin-route": "/result/index",
        "referer": f"{base_url}/result/index?authAppCode={app_code}",
    }


def request_json(method, url, headers, **kwargs):
    """请求接口，失败时最多重试三次。"""
    last_error = None
    for attempt in range(3):
        try:
            response = requests.request(
                method,
                url,
                headers=headers,
                timeout=60,
                **kwargs,
            )
            if response.status_code in [401, 403]:
                raise RuntimeError("登录已失效，请在浏览器重新登录质检系统")
            response.raise_for_status()
            body = response.json()
            if body.get("ret") != 0:
                raise RuntimeError(body.get("msg") or "接口返回失败")
            return body
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"接口请求失败：{last_error}")


def get_quality_item_map(headers):
    """分页读取质检项字典，返回名称到 ID 列表的映射。"""
    result = {}
    page_num = 1
    while True:
        body = request_json(
            "GET",
            HOST + "/item/list",
            headers,
            params={
                "pageNum": page_num,
                "pageSize": 500,
                "keyword": "",
            },
        )
        data = body.get("data") or {}
        rows = data.get("data") or []
        for row in rows:
            name = str(row.get("name") or "").strip()
            item_id = row.get("id")
            if name and item_id is not None:
                result.setdefault(name, []).append(item_id)

        pages = int(data.get("pages") or 1)
        if page_num >= pages or not rows:
            break
        page_num += 1
    return result


def get_session_types(headers):
    """读取所有会话类型，并排除启帆商调。"""
    body = request_json(
        "GET",
        HOST + "/session/type/list",
        headers,
    )
    session_types = []
    for name in body.get("data") or []:
        name = str(name).strip()
        if name and name != EXCLUDED_SESSION:
            session_types.append(name)
    if not session_types:
        raise RuntimeError("未获取到可用会话类型")
    return session_types


def get_time_windows(now=None):
    """生成最近三个已经完成的 10:00 到次日 10:00 窗口。"""
    now = now or datetime.now(TIMEZONE)
    anchor = now.replace(hour=10, minute=0, second=0, microsecond=0)
    if now < anchor:
        anchor -= timedelta(days=1)

    windows = []
    for days_ago in [3, 2, 1]:
        start = anchor - timedelta(days=days_ago)
        end = start + timedelta(days=1)
        windows.append((start, end))
    return anchor, windows


def fetch_item_window(headers, item_ids, session_types, start, end):
    """拉取一个质检项在一个时间窗口内的全部模型不合规记录。"""
    page_num = 1
    records = {}
    while True:
        payload = {
            "pageNum": page_num,
            "pageSize": PAGE_SIZE,
            "callDateStart": start.strftime("%Y-%m-%d %H:%M:%S"),
            # 接口结束时间包含边界，所以减一秒，避免相邻窗口重复。
            "callDateEnd": (end - timedelta(seconds=1)).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "queuePeriod": session_types,
            "queueId": [],
            "fundSource": [],
            "aiQualityResult": 0,
            "manualQualityResult": None,
            "violationQualityItem": item_ids,
        }
        body = request_json(
            "POST",
            HOST + "/page",
            headers,
            json=payload,
        )
        data = body.get("data") or {}
        rows = data.get("data") or []
        for row in rows:
            if str(row.get("queuePeriod") or "").strip() == EXCLUDED_SESSION:
                continue
            key = row.get("id") or row.get("qualityNo")
            records[str(key)] = row

        pages = int(data.get("pages") or 1)
        if page_num >= pages or not rows:
            break
        page_num += 1

    manual_bad = 0
    manual_good = 0
    for row in records.values():
        manual_result = row.get("manualQualityResult")
        if manual_result == 0 or str(manual_result) == "0":
            manual_bad += 1
        elif manual_result == 1 or str(manual_result) == "1":
            manual_good += 1

    return len(records), manual_bad, manual_good


def collect_statistics(headers, item_map, session_types, windows):
    """并发拉取每个质检项三个时间窗口的数据。"""
    statistics = {}
    unmatched = []
    futures = {}

    for name in TARGET_ITEMS:
        statistics[name] = {
            "matched": False,
            "counts": [0, 0, 0],
            "manual_bad": 0,
            "manual_good": 0,
        }
        item_ids = item_map.get(name)
        if not item_ids:
            unmatched.append(name)
            continue
        statistics[name]["matched"] = True

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        for name in TARGET_ITEMS:
            item_ids = item_map.get(name)
            if not item_ids:
                continue
            for window_index, (start, end) in enumerate(windows):
                future = executor.submit(
                    fetch_item_window,
                    headers,
                    item_ids,
                    session_types,
                    start,
                    end,
                )
                futures[future] = (name, window_index)

        total_tasks = len(futures)
        completed = 0
        for future in as_completed(futures):
            name, window_index = futures[future]
            count, manual_bad, manual_good = future.result()
            statistics[name]["counts"][window_index] = count
            statistics[name]["manual_bad"] += manual_bad
            statistics[name]["manual_good"] += manual_good
            completed += 1
            if completed % 25 == 0 or completed == total_tasks:
                print(f"拉取进度：{completed}/{total_tasks}")

    return statistics, unmatched


def analyze_statistics(statistics):
    """计算波动、准确率和预警状态。"""
    rows = []
    for name in TARGET_ITEMS:
        data = statistics[name]
        counts = data["counts"]
        previous_average = (counts[0] + counts[1]) / 2
        change = counts[2] - previous_average

        anomaly = "正常"
        if data["matched"] and change >= ANOMALY_THRESHOLD:
            anomaly = "异常增加"
        elif data["matched"] and change <= -ANOMALY_THRESHOLD:
            anomaly = "异常减少"
        elif not data["matched"]:
            anomaly = "未匹配"

        reviewed = data["manual_bad"] + data["manual_good"]
        accuracy = None
        if reviewed > 0:
            accuracy = data["manual_bad"] / reviewed

        accuracy_status = "正常"
        if not data["matched"]:
            accuracy_status = "未匹配"
        elif accuracy is None:
            accuracy_status = "待标注"
        elif reviewed < MIN_REVIEWED_FOR_ALERT:
            accuracy_status = "样本不足"
        elif accuracy < ACCURACY_THRESHOLD:
            accuracy_status = "低于60%预警"

        reasons = []
        if anomaly in ["异常增加", "异常减少"]:
            reasons.append(anomaly)
        if accuracy_status == "低于60%预警":
            reasons.append("准确率低")

        rows.append({
            "name": name,
            "matched": data["matched"],
            "counts": counts,
            "previous_average": previous_average,
            "change": change,
            "anomaly": anomaly,
            "manual_bad": data["manual_bad"],
            "manual_good": data["manual_good"],
            "reviewed": reviewed,
            "accuracy": accuracy,
            "accuracy_status": accuracy_status,
            "warning_reasons": reasons,
        })
    return rows


def md_text(value):
    """避免文本破坏 Markdown 表格。"""
    return str(value).replace("|", "\\|").replace("\n", " ")


def number_text(value):
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.1f}"


def accuracy_text(value):
    if value is None:
        return "N/A"
    return f"{value:.1%}"


def window_text(window):
    start, end = window
    return (
        start.strftime("%m-%d %H:%M")
        + "～"
        + end.strftime("%m-%d %H:%M")
    )


def build_excel(rows, windows, generated_at, output_path):
    """调用本地 Artifact Tool 生成包含两个工作表的 Excel。"""
    if not ARTIFACT_NODE.exists():
        raise RuntimeError(f"未找到 Node.js：{ARTIFACT_NODE}")
    if not EXCEL_BUILDER.exists():
        raise RuntimeError(f"未找到 Excel 构建器：{EXCEL_BUILDER}")

    excel_rows = []
    for row in rows:
        excel_rows.append({
            "name": row["name"],
            "counts": row["counts"],
            "previousAverage": row["previous_average"],
            "change": row["change"],
            "anomaly": row["anomaly"],
            "manualBad": row["manual_bad"],
            "manualGood": row["manual_good"],
            "reviewed": row["reviewed"],
            "accuracy": row["accuracy"],
            "accuracyStatus": row["accuracy_status"],
        })

    payload = {
        "generatedAt": generated_at.strftime("%Y-%m-%d %H:%M:%S"),
        "windows": [window_text(window) for window in windows],
        "excludedSession": EXCLUDED_SESSION,
        "minimumReviewed": MIN_REVIEWED_FOR_ALERT,
        "source": "/".join(HOST.split("/")[:3]) + "/",
        "rows": excel_rows,
    }
    result = subprocess.run(
        [str(ARTIFACT_NODE), str(EXCEL_BUILDER), str(output_path)],
        input=json.dumps(payload, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=180,
        check=False,
    )
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"Excel 生成失败：{message}")


def build_markdown(rows, windows, unmatched, generated_at):
    """将分析结果拼成 Markdown 字符串。"""
    accuracy_warnings = [
        row for row in rows
        if row["accuracy_status"] == "低于60%预警"
    ]
    anomaly_warnings = [
        row for row in rows
        if row["anomaly"] in ["异常增加", "异常减少"]
    ]

    lines = [
        "# 催收质检当日质检报告",
        "",
        f"- 生成时间：{generated_at.strftime('%Y-%m-%d %H:%M:%S')}",
        (
            "- 数量变化规则：最新日数量减去前两日平均值，"
            f"差值 ≥ {ANOMALY_THRESHOLD} 或 ≤ -{ANOMALY_THRESHOLD} 时预警"
        ),
        (
            "- 准确率规则：人工不合规 ÷ "
            "（人工不合规 + 人工合规）；"
            f"近三日已复检量 ≥ {MIN_REVIEWED_FOR_ALERT} 且准确率低于60%时预警"
        ),
        "",
        "## 时间窗口",
        "",
        f"- D-2：{window_text(windows[0])}",
        f"- D-1：{window_text(windows[1])}",
        f"- 最新日：{window_text(windows[2])}",
        "",
        "## 预警摘要",
        "",
        f"- 数量变化预警：{len(anomaly_warnings)} 个质检项",
        f"- 准确率预警：{len(accuracy_warnings)} 个质检项",
        "",
        "## 数量变化预警质检项",
        "",
        "| 质检项 | 波动状态 | D-2 | D-1 | 最新日 | 前两日均值 | 差值 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]

    if anomaly_warnings:
        for row in anomaly_warnings:
            lines.append(
                "| "
                + md_text(row["name"])
                + f" | {row['anomaly']}"
                + f" | {row['counts'][0]}"
                + f" | {row['counts'][1]}"
                + f" | {row['counts'][2]}"
                + f" | {number_text(row['previous_average'])}"
                + f" | {number_text(row['change'])} |"
            )
    else:
        lines.append("| 无 | 无 | 0 | 0 | 0 | 0 | 0 |")

    lines.extend([
        "",
        "## 准确率预警质检项",
        "",
        "| 质检项 | 三日模型不合规 | 人工不合规 | 人工合规 | 已复检量 | 准确率 |",
        "|---|---:|---:|---:|---:|---:|",
    ])

    if accuracy_warnings:
        for row in accuracy_warnings:
            lines.append(
                "| "
                + md_text(row["name"])
                + f" | {sum(row['counts'])}"
                + f" | {row['manual_bad']}"
                + f" | {row['manual_good']}"
                + f" | {row['reviewed']}"
                + f" | {accuracy_text(row['accuracy'])} |"
            )
    else:
        lines.append("| 无 | 0 | 0 | 0 | 0 | N/A |")

    lines.append("")
    return "\n".join(lines)


def main():
    print("正在读取浏览器登录 Cookie...")
    cookie = load_cookie()
    headers = make_headers(cookie)

    print("正在读取质检项和会话类型字典...")
    item_map = get_quality_item_map(headers)
    session_types = get_session_types(headers)

    anchor, windows = get_time_windows()
    print("统计窗口：")
    for window in windows:
        print("  " + window_text(window))

    statistics, unmatched = collect_statistics(
        headers,
        item_map,
        session_types,
        windows,
    )
    rows = analyze_statistics(statistics)
    generated_at = datetime.now(TIMEZONE)
    report_md = build_markdown(
        rows,
        windows,
        unmatched,
        generated_at,
    )

    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    base_name = "qc_quality_warning_" + anchor.strftime("%Y%m%d_%H%M")
    report_path = DOWNLOAD_DIR / (base_name + ".md")
    excel_path = DOWNLOAD_DIR / (base_name + ".xlsx")
    report_path.write_text(report_md, encoding="utf-8")
    build_excel(rows, windows, generated_at, excel_path)

    # 输出 Markdown 字符串，同时保存 Markdown 和 Excel。
    print("\n" + report_md)
    print(f"\nMarkdown 已保存：{report_path}")
    print(f"Excel 已保存：{excel_path}")
    return report_md


if __name__ == "__main__":
    main()
