import os
import requests
from datetime import date as date_cls
from dotenv import load_dotenv
from datetime import datetime
from zoneinfo import ZoneInfo

load_dotenv()

from resume_api import get_counts   # adjust import if needed

SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL")


def send_to_slack(text: str):
    if not SLACK_WEBHOOK_URL:
        raise RuntimeError("SLACK_WEBHOOK_URL is not set")

    resp = requests.post(
        SLACK_WEBHOOK_URL,
        json={"text": text},
        timeout=10,
    )
    resp.raise_for_status()

def format_bid_count_report(report: dict) -> str:
    lines = []
    lines.append("🐷 *Bid Count Report*")
    lines.append(f"📅 Date: *{report['date']}*")
    lines.append("")

    for resume, count in sorted(report["counts"].items()):
        display = resume.replace("_", " ").title()

        if count > 100:
            emoji = "🟢"
        elif count > 30:
            emoji = "🟡"
        else:
            emoji = "🔴"

        lines.append(f"{emoji} *{display}*: {count}")

    lines.append("")
    lines.append(f"📊 *Total bids:* {report['total']}")

    return "\n".join(lines)


def today_cet() -> str:
    return datetime.now(ZoneInfo("Europe/Berlin")).strftime("%Y-%m-%d")

def send_daily_bid_report(target_date: str | None = None):
    if target_date is None:
        target_date = today_cet()

    report = get_counts(target_date)
    message = format_bid_count_report(report)
    send_to_slack(message)

if __name__ == "__main__":
    send_daily_bid_report("2025-12-17")
