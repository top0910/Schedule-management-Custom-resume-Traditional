import os
import re
import json
import requests
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

DATA_PATH = Path(__file__).parent / "data/schedules"
SLACK_WEBHOOK = os.getenv("SLACK_WEBHOOK_URL")
ASSIGNEE_MAP = json.loads(os.getenv("SLACK_ASSIGNEE_MAP", "{}"))
NOTIFIED_FILE = Path(__file__).parent / "notified.json"

def load_notified():
    if os.path.exists(NOTIFIED_FILE):
        try:
            return json.load(open(NOTIFIED_FILE, "r"))
        except:
            return {}
    return {}

def save_notified(data):
    with open(NOTIFIED_FILE, "w") as f:
        json.dump(data, f, indent=2)

def load_all_schedules():
    all_items = []

    for root, _, files in os.walk(DATA_PATH):
        for f in files:
            if not f.endswith(".json"):
                continue

            path = os.path.join(root, f)
            profile_name = f.replace(".json", "")   # 👈 Extract name

            try:
                with open(path, "r", encoding="utf-8") as fp:
                    data = json.load(fp)

                    # Case 1: file contains a LIST
                    if isinstance(data, list):
                        for item in data:
                            if isinstance(item, dict):
                                item["profile_name"] = profile_name  # 👈 Inject
                                all_items.append(item)
                            else:
                                print(f"⚠️ Non-dict item ignored in list {path}")

                    # Case 2: file contains a SINGLE OBJECT
                    elif isinstance(data, dict):
                        data["profile_name"] = profile_name  # 👈 Inject
                        all_items.append(data)

                    else:
                        print(f"⚠️ Unknown JSON format in {path}")

            except Exception as e:
                print(f"❌ Failed to load {path}: {e}")

    return all_items

def parse_interview_datetime(dt: str) -> datetime | None:
    if not dt or not isinstance(dt, str):
        return None

    dt = dt.strip()

    # 1️⃣ Already ISO? let python parse it
    try:
        return datetime.fromisoformat(dt.replace("Z", "+00:00"))
    except:
        pass

    # 2️⃣ Match CET/CEST format
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2}:\d{2})\s*(CET|CEST)$", dt, re.I)
    if m:
        date, time, zone = m.groups()
        offset = "+02:00" if zone.upper() == "CEST" else "+01:00"
        iso = f"{date}T{time}{offset}"
        return datetime.fromisoformat(iso)

    # 3️⃣ Match without seconds
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})\s*(CET|CEST)$", dt, re.I)
    if m:
        date, time, zone = m.groups()
        offset = "+02:00" if zone.upper() == "CEST" else "+01:00"
        iso = f"{date}T{time}:00{offset}"
        return datetime.fromisoformat(iso)

    print(f"⚠️ Unknown datetime format: {dt}")
    return None

def notify_slack(text):
    requests.post(SLACK_WEBHOOK, json={"text": text})

def main():
    notified = load_notified()

    now = datetime.now(ZoneInfo("CET"))
    threshold = now + timedelta(minutes=10)

    for s in load_all_schedules():
        dt = s.get("interview_datetime")
        if not dt:
            continue

        interview_time = parse_interview_datetime(dt)

        if not interview_time:
            continue
        
        key = f"{s['profile_name']}:{s['company_name']}:{s['role_name']}:{dt}"
        if key in notified:
            continue

        if now <= interview_time <= threshold:
            assignee = s.get("assignee") or "Unassigned"
            slack_user = ASSIGNEE_MAP.get(assignee, "")
            
            msg = (
                f"===================================================================\n"
                f"⏰ *Interview in 10 mins!*\n"
                f"👤 *{s['profile_name']}*\n"
                f"🏢 *{s['company_name']}* – {s['role_name']}\n"
                f"🔗 {s.get('interview_link','-')}\n"
                f"👥 Assignee: <@{slack_user}> {assignee}\n"
                f"🕒 {dt}\n"
                f"===================================================================\n"
            )
            notify_slack(msg)
            notified[key] = now.isoformat()
    
    save_notified(notified)

if __name__ == "__main__":
    main()
