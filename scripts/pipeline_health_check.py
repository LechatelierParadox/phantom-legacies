#!/usr/bin/env python3
"""pipeline_health_check.py — VPS-side automated pipeline health check.
Runs after the last daily pipeline run (cron: 0 19 * * *).
Posts a health report to Discord #phantom-planning and Telegram #system-health.
Flags: token expiry, failed runs, disk issues, container health.
"""
import os, sys, json, re, subprocess, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ── Config ──────────────────────────────────────────────────────────────────
ENV_FILE = "/root/openclaw/.env"
LOG_FILE = "/var/log/phantom-auto.log"
RENDERS_DIR = "/renders"
DISCORD_WEBHOOK_VAR = "DISCORD_PHANTOM_PLANNING_WEBHOOK"  # from .env

# Telegram — read bot token from Sagira's config at runtime
OPENCLAW_CONFIG = "/root/.openclaw/openclaw.json"
TG_GROUP_ID = "-1003486911500"
TG_SYSTEM_HEALTH_TOPIC = 108

def get_telegram_bot_token():
    try:
        with open(OPENCLAW_CONFIG) as f:
            cfg = json.load(f)
        return cfg.get("channels", {}).get("telegram", {}).get("botToken", "")
    except Exception:
        return ""

def send_telegram(bot_token, message):
    text = message.replace("**", "")  # Strip markdown for plain text
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = json.dumps({
        "chat_id": TG_GROUP_ID,
        "message_thread_id": TG_SYSTEM_HEALTH_TOPIC,
        "text": text,
    }).encode()
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as e:
        print(f"Telegram send failed: {e}", file=sys.stderr)
        return False


def load_env():
    env = {}
    with open(ENV_FILE) as f:
        for line in f:
            if "=" in line and not line.startswith("#"):
                k, v = line.strip().split("=", 1)
                env[k] = v
    return env

def check_pipeline_runs():
    """Check today's pipeline runs from the log."""
    today = datetime.now().strftime("%Y-%m-%d")
    runs = []
    try:
        with open(LOG_FILE) as f:
            for line in f:
                line = line.strip()
                if line.startswith("{"):
                    try:
                        data = json.loads(line)
                        if data.get("date") == today:
                            runs.append(data)
                    except json.JSONDecodeError:
                        pass
    except FileNotFoundError:
        return [], "Log file missing"

    succeeded = sum(1 for r in runs if r.get("status") == "ok")
    failed = [r for r in runs if r.get("status") != "ok"]
    return runs, None

def check_tokens(env):
    """Check all platform tokens."""
    results = {}

    # Instagram
    try:
        token = env.get("IG_ACCESS_TOKEN", "")
        if not token:
            results["IG"] = "MISSING"
        else:
            url = f"https://graph.instagram.com/me?fields=id&access_token={token}"
            req = urllib.request.Request(url, headers={"User-Agent": "PL/1.0"})
            urllib.request.urlopen(req, timeout=10)
            results["IG"] = "OK"
    except Exception as e:
        results["IG"] = f"DEAD"

    # Facebook
    try:
        fb_token = env.get("FB_PAGE_ACCESS_TOKEN", "")
        if not fb_token:
            results["FB"] = "MISSING"
        else:
            url = f"https://graph.facebook.com/v22.0/${FB_PAGE_ID}?fields=name&access_token={fb_token}"
            req = urllib.request.Request(url, headers={"User-Agent": "PL/1.0"})
            urllib.request.urlopen(req, timeout=10)
            results["FB"] = "OK"
    except Exception:
        results["FB"] = "DEAD"

    # YouTube (just check refresh token exists)
    results["YT"] = "OK" if env.get("YOUTUBE_REFRESH_TOKEN") else "MISSING"

    # Twitter
    try:
        import tweepy
        auth = tweepy.OAuthHandler(env.get("X_API_KEY", ""), env.get("X_API_SECRET", ""))
        auth.set_access_token(env.get("X_ACCESS_TOKEN", ""), env.get("X_ACCESS_SECRET", ""))
        api = tweepy.API(auth)
        api.verify_credentials()
        results["TW"] = "OK"
    except Exception:
        results["TW"] = "DEAD"

    return results

def check_disk():
    """Check render disk usage."""
    try:
        result = subprocess.run(["du", "-sh", RENDERS_DIR], capture_output=True, text=True, timeout=10)
        size = result.stdout.strip().split()[0] if result.stdout else "?"
        count = len(list(Path(RENDERS_DIR).glob("*.mp4")))
        return size, count
    except Exception:
        return "?", 0

def check_container():
    """Check Remotion container status."""
    try:
        result = subprocess.run(
            ["docker", "ps", "--filter", "name=remotion-renderer", "--format", "{{.Status}}"],
            capture_output=True, text=True, timeout=10
        )
        status = result.stdout.strip()
        return status if status else "NOT RUNNING"
    except Exception:
        return "ERROR"

def send_discord(webhook_url, message):
    """Send message to Discord webhook."""
    payload = json.dumps({"content": message}).encode()
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "PL/1.0"},
        method="POST"
    )
    try:
        urllib.request.urlopen(req, timeout=15)
        return True
    except Exception as e:
        print(f"Discord send failed: {e}", file=sys.stderr)
        return False

def main():
    env = load_env()
    today = datetime.now().strftime("%Y-%m-%d")

    # 1. Pipeline runs
    runs, log_error = check_pipeline_runs()
    total = len(runs)
    succeeded = sum(1 for r in runs if r.get("status") == "ok")
    failed_runs = [r for r in runs if r.get("status") != "ok"]

    # 2. Tokens
    tokens = check_tokens(env)

    # 3. Disk
    disk_size, render_count = check_disk()

    # 4. Container
    container_status = check_container()

    # ── Build report ────────────────────────────────────────────────────────
    issues = []
    severity = "green"

    # Pipeline issues
    if total == 0:
        issues.append("🚨 No pipeline runs today")
        severity = "critical"
    elif len(failed_runs) > 0:
        for fr in failed_runs:
            for r in fr.get("results", []):
                if not r.get("success"):
                    issues.append(f"⚠️ Rank {r.get('rank','?')} failed: {r.get('error','unknown')}")
        if succeeded == 0:
            severity = "critical"
        else:
            severity = "warning"

    # Token issues
    dead_tokens = [k for k, v in tokens.items() if v != "OK"]
    if dead_tokens:
        for t in dead_tokens:
            issues.append(f"🚨 {t} token: {tokens[t]}")
        severity = "critical" if any(t in ["IG", "YT"] for t in dead_tokens) else max(severity, "warning")

    # Container issues
    if "NOT RUNNING" in container_status or "ERROR" in container_status:
        issues.append(f"🚨 Remotion container: {container_status}")
        severity = "critical"

    # Disk issues
    try:
        size_mb = float(re.sub(r'[^0-9.]', '', disk_size))
        unit = disk_size[-1]
        if unit == 'G' and size_mb > 5:
            issues.append(f"⚠️ Disk usage high: {disk_size}")
            severity = max(severity, "warning")
    except:
        pass

    # Status emoji
    emoji = {"green": "✅", "warning": "⚠️", "critical": "🚨"}.get(severity, "❓")

    # Token status line
    token_line = " | ".join(f"{k} {'✅' if v == 'OK' else '❌'}" for k, v in tokens.items())

    # Platform URLs from today
    yt_count = sum(1 for r in runs for res in r.get("results", []) if res.get("youtube_url"))
    fb_count = sum(1 for r in runs for res in r.get("results", []) if res.get("facebook_url"))
    tw_count = sum(1 for r in runs for res in r.get("results", []) if res.get("twitter_url"))

    report = f"""{emoji} **Phantom Legacies Health Check** ({today})

**Pipeline:** {succeeded}/{total} runs succeeded | YT: {yt_count} | FB: {fb_count} | TW: {tw_count}
**Tokens:** {token_line}
**Disk:** {disk_size}, {render_count} renders
**Container:** remotion-renderer {container_status}"""

    if issues:
        report += "\n\n**Issues:**\n" + "\n".join(f"- {i}" for i in issues)
    else:
        report += "\n\nNo issues detected."

    print(report)

    # Auto-fix: attempt known fixes for detected issues
    fixable = []
    for k, v in tokens.items():
        if v != "OK" and k == "IG":
            fixable.append("IG")
    if "NOT RUNNING" in container_status or "ERROR" in container_status:
        fixable.append("remotion")
    try:
        size_val = float(re.sub(r'[^0-9.]', '', disk_size))
        if disk_size.endswith('G') and size_val > 5:
            fixable.append("disk")
    except:
        pass

    if fixable:
        print(f"\n[Autofix] Attempting fixes for: {', '.join(fixable)}", file=sys.stderr)
        try:
            fix_result = subprocess.run(
                [sys.executable, os.path.join(os.path.dirname(__file__), "pipeline_autofix.py")] + fixable,
                capture_output=True, text=True, timeout=180
            )
            print(fix_result.stdout, file=sys.stderr)
            report += f"\n\n**Autofix:** {fix_result.stdout.strip()}"
        except Exception as e:
            print(f"[Autofix] Failed to run: {e}", file=sys.stderr)

    # Send to Discord
    webhook = env.get(DISCORD_WEBHOOK_VAR, "")
    if webhook:
        sent = send_discord(webhook, report)
        if sent:
            print("\n[Sent to Discord]", file=sys.stderr)
    else:
        print("\n[No Discord webhook configured — skipping]", file=sys.stderr)

    # Send to Telegram System Health topic
    tg_token = get_telegram_bot_token()
    if tg_token:
        sent_tg = send_telegram(tg_token, report)
        if sent_tg:
            print("[Sent to Telegram #system-health]", file=sys.stderr)
    else:
        print("[No Telegram bot token found — skipping]", file=sys.stderr)

if __name__ == "__main__":
    main()
