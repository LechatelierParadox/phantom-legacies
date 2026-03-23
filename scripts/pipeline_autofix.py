#!/usr/bin/env python3
"""pipeline_autofix.py — Autonomous pipeline issue resolver.
Called by pipeline_health_check.py when issues are detected.
Attempts known fixes, reports results to Telegram System Health topic.
"""
import os, sys, json, subprocess, urllib.request
from datetime import datetime

OPENCLAW_CONFIG = "/root/.openclaw/openclaw.json"
TG_GROUP_ID = "-1003486911500"
TG_SYSTEM_HEALTH_TOPIC = 108
ENV_FILE = "/root/openclaw/.env"
SCRIPTS_DIR = "/root/.openclaw/workspace/skills/phantom-legacies/scripts"

def get_telegram_bot_token():
    try:
        with open(OPENCLAW_CONFIG) as f:
            cfg = json.load(f)
        return cfg.get("channels", {}).get("telegram", {}).get("botToken", "")
    except Exception:
        return ""

def send_telegram(message):
    token = get_telegram_bot_token()
    if not token:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": TG_GROUP_ID,
        "message_thread_id": TG_SYSTEM_HEALTH_TOPIC,
        "text": message,
    }).encode()
    req = urllib.request.Request(url, data=payload,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception:
        return False

def load_env():
    env = {}
    with open(ENV_FILE) as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                env[k] = v
    return env

def fix_ig_token():
    """Attempt Instagram token refresh."""
    try:
        result = subprocess.run(
            ["python3", f"{SCRIPTS_DIR}/refresh_ig_token.py"],
            capture_output=True, text=True, timeout=30,
            cwd=os.path.dirname(SCRIPTS_DIR),
            env={**os.environ, "VIRTUAL_ENV": f"{os.path.dirname(SCRIPTS_DIR)}/venv"}
        )
        if result.returncode == 0:
            return True, "IG token refreshed successfully"
        return False, f"Refresh failed: {result.stderr[:100]}"
    except Exception as e:
        return False, f"Refresh error: {str(e)[:100]}"

def fix_remotion_container():
    """Restart remotion-renderer if not running."""
    try:
        result = subprocess.run(
            ["docker", "restart", "remotion-renderer"],
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0:
            return True, "remotion-renderer restarted"
        return False, f"Restart failed: {result.stderr[:100]}"
    except Exception as e:
        return False, f"Restart error: {str(e)[:100]}"

def fix_disk_usage():
    """Run cleanup script if disk is high."""
    try:
        result = subprocess.run(
            ["bash", f"{SCRIPTS_DIR}/cleanup_renders.sh"],
            capture_output=True, text=True, timeout=120
        )
        if result.returncode == 0:
            return True, f"Cleanup completed: {result.stdout.strip()[:100]}"
        return False, f"Cleanup failed: {result.stderr[:100]}"
    except Exception as e:
        return False, f"Cleanup error: {str(e)[:100]}"

# Map issue types to fix functions
FIXERS = {
    "IG": fix_ig_token,
    "remotion": fix_remotion_container,
    "disk": fix_disk_usage,
}

def main():
    """Accept issue codes as args, attempt fixes, report results."""
    if len(sys.argv) < 2:
        print("Usage: pipeline_autofix.py <issue1> [issue2] ...")
        print("Issues: IG, remotion, disk")
        sys.exit(1)

    issues = sys.argv[1:]
    results = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    for issue in issues:
        fixer = FIXERS.get(issue)
        if fixer:
            success, msg = fixer()
            emoji = "+" if success else "x"
            results.append(f"[{emoji}] {issue}: {msg}")
        else:
            results.append(f"[?] {issue}: no autofix available (needs manual intervention)")

    report = f"Pipeline Autofix ({now})\n" + "\n".join(results)
    print(report)

    # Alert on any failures
    failures = [r for r in results if "[x]" in r or "[?]" in r]
    if failures:
        alert = f"AUTOFIX INCOMPLETE ({now})\n\nThese need manual attention:\n" + "\n".join(failures)
        send_telegram(alert)
    else:
        send_telegram(f"AUTOFIX OK ({now})\n\nAll issues resolved:\n" + "\n".join(results))

if __name__ == "__main__":
    main()
