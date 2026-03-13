#!/usr/bin/env python3
"""Auto-refresh IG long-lived token. Run monthly via cron.
Long-lived tokens last ~60 days. This refreshes them to extend.
No args needed — reads current token from .env.
"""
import os, sys, json, urllib.request, urllib.error, re

ENV_FILE = os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

def load_env_var(name):
    if os.path.exists(ENV_FILE):
        for line in open(ENV_FILE):
            if line.strip().startswith(f"{name}="):
                return line.strip().split("=", 1)[1]
    return os.environ.get(name)

def main():
    token = load_env_var("IG_ACCESS_TOKEN")
    if not token:
        print("ERROR: IG_ACCESS_TOKEN not found in .env", file=sys.stderr)
        sys.exit(1)

    # Refresh long-lived token (extends expiry by 60 days)
    url = f"https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token={token}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PhantomLegacies/1.0"})
        resp = urllib.request.urlopen(req, timeout=15)
        data = json.loads(resp.read())
        new_token = data["access_token"]
        expires = data.get("expires_in", 0)
        days = int(expires) // 86400 if expires else "unknown"

        # Update .env
        with open(ENV_FILE) as f:
            env = f.read()
        env = re.sub(r'IG_ACCESS_TOKEN=.*', f'IG_ACCESS_TOKEN={new_token}', env)
        with open(ENV_FILE, "w") as f:
            f.write(env)

        print(f"[ig_refresh] Token refreshed, expires in {days} days", file=sys.stderr)

        # Discord notification
        webhook = load_env_var("DISCORD_PHANTOM_PLANNING_WEBHOOK")
        if webhook:
            msg = json.dumps({"content": f"IG token auto-refreshed. Valid for {days} more days."}).encode()
            req2 = urllib.request.Request(webhook, data=msg, headers={
                "Content-Type": "application/json", "User-Agent": "PhantomLegacies/1.0"})
            urllib.request.urlopen(req2, timeout=10)

    except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"[ig_refresh] FAILED: {body}", file=sys.stderr)
        # Alert on Discord
        webhook = load_env_var("DISCORD_PHANTOM_PLANNING_WEBHOOK")
        if webhook:
            alert = f"IG Token Refresh Failed - manual action needed! Error: {body[:200]}"
            msg = json.dumps({"content": alert}).encode()
            req2 = urllib.request.Request(webhook, data=msg, headers={
                "Content-Type": "application/json", "User-Agent": "PhantomLegacies/1.0"})
            try:
                urllib.request.urlopen(req2, timeout=10)
            except Exception:
                pass
        sys.exit(1)

if __name__ == "__main__":
    main()
