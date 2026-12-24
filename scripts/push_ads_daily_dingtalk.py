#!/usr/bin/env python3
"""Push previous-day Ads metrics to a DingTalk custom robot."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from ads_mcp_client import AdsMCPClient, AdsMCPError  # noqa: E402

REPORT_URL = "https://penghuan456ph-code.github.io/ua-report-dashboard/ads-daily-report.html"
KEYWORD = "Ads日报"


def utc_today() -> date:
    override = os.environ.get("ADS_AS_OF")
    if override:
        return date.fromisoformat(override)
    return datetime.now(timezone.utc).date()


def d1_complete(row_date: str, as_of: date) -> bool:
    return as_of >= date.fromisoformat(row_date) + timedelta(days=2)


def drop_summary(rows: list[dict]) -> list[dict]:
    return [r for r in rows if str(r.get("dt") or "").strip()]


def money(v) -> str:
    if v is None or v == "":
        return "—"
    return f"${float(v):,.2f}"


def num(v) -> str:
    if v is None or v == "":
        return "—"
    return f"{int(round(float(v))):,}"


def pct(v) -> str:
    if v is None or v == "":
        return "—"
    return f"{float(v) * 100:.2f}%"


def query_daily(client: AdsMCPClient, package: str, start: str, end: str, columns: list[str]) -> dict[str, dict]:
    args = {
        "app_name": "yaahlan",
        "time_unit": "daily",
        "response_format": "json",
        "columns": columns,
        "base_query": [
            {"name": "dt", "op": "[]", "values": [start, end]},
            {"name": "package", "op": "IN", "values": [package]},
        ],
    }
    try:
        result = client.call_tool("query_ads_report", args)
    except AdsMCPError as exc:
        if "rate limit" not in str(exc).lower():
            raise
        time.sleep(8)
        result = client.call_tool("query_ads_report", args)
    if not isinstance(result, dict) or result.get("response_format") not in (None, "json"):
        raise AdsMCPError(f"Unexpected Ads response for {package}: {str(result)[:300]}")
    rows = drop_summary(result.get("data") or [])
    return {r["dt"]: r for r in rows if r.get("dt")}


def build_markdown(as_of: date, yaahlan: dict, yaha_yesterday: dict, yaha_retention_row: dict | None, retention_date: str) -> str:
    yesterday = (as_of - timedelta(days=1)).isoformat()
    lines = [
        f"### {KEYWORD} · {yesterday}（UTC）",
        "",
        "**Yaahlan**",
        f"- 花费：{money(yaahlan.get('cash_cost'))}",
        f"- 注册数：{num(yaahlan.get('signup'))}",
        f"- 注册成本：{money(yaahlan.get('cost_per_signup_oversea'))}",
        f"- LTV(0)/CAC-排大R：{pct(yaahlan.get('af_nonr_signup_roas_0'))}",
        "",
        "**Yaha**",
        f"- 花费：{money(yaha_yesterday.get('cash_cost'))}",
        f"- 注册数：{num(yaha_yesterday.get('signup'))}",
        f"- 注册成本：{money(yaha_yesterday.get('cost_per_signup_oversea'))}",
        f"- LTV(0)/CAC-排大R：{pct(yaha_yesterday.get('af_nonr_signup_roas_0'))}",
    ]
    if yaha_retention_row and d1_complete(retention_date, as_of):
        lines.append(
            f"- Day0留存（设备，{retention_date}）：{pct(yaha_retention_row.get('af_returned_1day_per_af_signup'))}"
        )
    else:
        lines.append("- Day0留存（设备）：—")
    lines.extend(
        [
            "",
            f"口径：Ads 投后 · 花费=现金花费 · 注册成本=平均注册成本（用户维度）",
            f"Yaha Day0留存仅展示已跑完日期（as_of 前 2 天及更早）",
            f"[打开 Ads 日报]({REPORT_URL})",
        ]
    )
    return "\n".join(lines)


def signed_url(webhook: str, secret: str) -> str:
    timestamp = str(round(time.time() * 1000))
    string_to_sign = f"{timestamp}\n{secret}"
    digest = hmac.new(secret.encode("utf-8"), string_to_sign.encode("utf-8"), hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(digest))
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={timestamp}&sign={sign}"


def send_dingtalk(webhook: str, secret: str, title: str, text: str) -> None:
    payload = {
        "msgtype": "markdown",
        "markdown": {"title": title, "text": text},
    }
    req = urllib.request.Request(
        signed_url(webhook, secret),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"DingTalk HTTP {exc.code}: {detail[:300]}") from exc
    if int(body.get("errcode", -1)) != 0:
        raise RuntimeError(f"DingTalk error: {body}")


def main() -> None:
    dry_run = os.environ.get("DINGTALK_DRY_RUN") == "1"
    as_of = utc_today()
    yesterday = (as_of - timedelta(days=1)).isoformat()
    retention_date = (as_of - timedelta(days=2)).isoformat()

    client = AdsMCPClient(os.environ.get("ADS_MCP_TOKEN", ""), os.environ.get("ADS_USER_NAME"))
    client.initialize()
    client.call_tool("get_ads_report_fields", {"app_name": "yaahlan"})

    yaahlan_rows = query_daily(
        client,
        "yaahlan",
        yesterday,
        yesterday,
        ["cash_cost", "signup", "cost_per_signup_oversea", "af_nonr_signup_roas_0"],
    )
    yaha_rows = query_daily(
        client,
        "yaha",
        retention_date,
        yesterday,
        [
            "cash_cost",
            "signup",
            "cost_per_signup_oversea",
            "af_returned_1day_per_af_signup",
            "af_nonr_signup_roas_0",
        ],
    )
    if yesterday not in yaahlan_rows:
        raise SystemExit(f"Yaahlan missing {yesterday}")
    if yesterday not in yaha_rows:
        raise SystemExit(f"Yaha missing {yesterday}")

    text = build_markdown(
        as_of,
        yaahlan_rows[yesterday],
        yaha_rows[yesterday],
        yaha_rows.get(retention_date),
        retention_date,
    )
    title = f"{KEYWORD} {yesterday}"
    print(text)
    if dry_run:
        print("DRY_RUN skip send")
        return

    webhook = os.environ.get("DINGTALK_WEBHOOK", "").strip()
    secret = os.environ.get("DINGTALK_SECRET", "").strip()
    if not webhook or not secret:
        raise SystemExit("DINGTALK_WEBHOOK or DINGTALK_SECRET is empty")
    send_dingtalk(webhook, secret, title, text)
    print("sent")


if __name__ == "__main__":
    try:
        main()
    except AdsMCPError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
