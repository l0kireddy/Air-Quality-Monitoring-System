"""Simple alert sender.

If ALERT_WEBHOOK is set (env or .env) this module will POST JSON payloads there.
"""
import os
import json
import requests
from datetime import datetime


def send_alert(message: str, data: dict = None):
    payload = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "message": message,
        "data": data or {},
    }
    webhook = os.environ.get("ALERT_WEBHOOK")
    if not webhook:
        # fallback: print to stderr
        print("ALERT:", json.dumps(payload), flush=True)
        return
    try:
        headers = {"Content-Type": "application/json"}
        resp = requests.post(webhook, json=payload, headers=headers, timeout=5)
        if resp.status_code >= 400:
            print(f"Alert webhook failed: {resp.status_code} {resp.text}")
    except Exception as e:
        print("Alert send error:", e)
