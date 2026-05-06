import os
import json
import httpx
from dotenv import load_dotenv

# ------------------------------------------------
# 1️⃣ Load .env variables
# ------------------------------------------------
load_dotenv()

SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL")
ASSIGNEE_MAP_RAW = os.getenv("SLACK_ASSIGNEE_MAP", "{}")

try:
    SLACK_ASSIGNEE_MAP = json.loads(ASSIGNEE_MAP_RAW)
except Exception:
    raise Exception("❌ SLACK_ASSIGNEE_MAP is NOT valid JSON")

if not SLACK_WEBHOOK_URL:
    raise Exception("❌ Missing SLACK_WEBHOOK_URL in .env")

if not SLACK_ASSIGNEE_MAP:
    raise Exception("❌ SLACK_ASSIGNEE_MAP is empty - no Slack users found")


# ------------------------------------------------
# 2️⃣ Select a sample assignee (NINI if exists)
# ------------------------------------------------
assignee_name = (
    "NINI" if "NINI" in SLACK_ASSIGNEE_MAP
    else list(SLACK_ASSIGNEE_MAP.keys())[0]
)

assignee_id = SLACK_ASSIGNEE_MAP[assignee_name]

print(f"➡️ Using test assignee: {assignee_name} ({assignee_id})")


# ------------------------------------------------
# 3️⃣ Build Slack message
# ------------------------------------------------
payload = {
    "text": (
        f"🚨 *TEST SCHEDULE REMINDER*\n"
        f"👉 Interview coming soon!\n\n"
        f"👤 Assignee: <@{assignee_id}> ({assignee_name})\n"
        f"🏢 Company: Test Company\n"
        f"💼 Role: Senior Backend Engineer\n"
        f"🕒 Date: 2025-01-20 14:30 CET\n"
        f"🔗 https://meet.example.com"
    )
}


# ------------------------------------------------
# 4️⃣ Send to Slack
# ------------------------------------------------
async def send():
    async with httpx.AsyncClient() as client:
        res = await client.post(
            SLACK_WEBHOOK_URL,
            json=payload,
            timeout=10,
        )
        print("➡️ Status:", res.status_code)

        if res.status_code != 200:
            print("❌ Slack error:", res.text)
        else:
            print("✅ Message sent successfully")


if __name__ == "__main__":
    import asyncio
    asyncio.run(send())
