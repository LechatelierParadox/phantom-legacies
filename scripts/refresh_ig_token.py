#!/usr/bin/env python3
"""Refresh IG Login token: exchange short-lived → long-lived, update .env"""
import sys, urllib.request, json, urllib.error, re, os

ENV_FILE = os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

# Load IG_APP_SECRET from .env (never hardcode secrets)
IG_APP_SECRET = None
if os.path.exists(ENV_FILE):
    for line in open(ENV_FILE):
        if line.strip().startswith("IG_APP_SECRET="):
            IG_APP_SECRET = line.strip().split("=", 1)[1]
            break
if not IG_APP_SECRET:
    print("ERROR: IG_APP_SECRET not found in .env")
    sys.exit(1)

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 refresh_ig_token.py <short-lived-token>")
        sys.exit(1)

    token = sys.argv[1].strip()
    print(f"[1/4] Token received ({len(token)} chars)")

    # Verify short-lived token
    try:
        url = f"https://graph.instagram.com/me?fields=id,username&access_token={token}"
        req = urllib.request.Request(url, headers={"User-Agent": "PhantomLegacies/1.0"})
        resp = urllib.request.urlopen(req, timeout=15)
        me = json.loads(resp.read())
        print(f"[2/4] Verified: @{me['username']} (ID: {me['id']})")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"FAILED: Token invalid — {body}")
        sys.exit(1)

    # Exchange for long-lived token
    try:
        url = f"https://graph.instagram.com/access_token?grant_type=ig_exchange_token&client_secret={IG_APP_SECRET}&access_token={token}"
        req = urllib.request.Request(url, headers={"User-Agent": "PhantomLegacies/1.0"})
        resp = urllib.request.urlopen(req, timeout=15)
        data = json.loads(resp.read())
        ll_token = data["access_token"]
        expires = data.get("expires_in", "unknown")
        print(f"[3/4] Long-lived token obtained ({len(ll_token)} chars, expires in {int(expires)//86400} days)")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"FAILED: Exchange error — {body}")
        sys.exit(1)

    # Update .env
    with open(ENV_FILE, "r") as f:
        env = f.read()

    # Update IG_ACCESS_TOKEN
    env = re.sub(r'IG_ACCESS_TOKEN=.*', f'IG_ACCESS_TOKEN={ll_token}', env)
    # Update IG_USER_ID
    env = re.sub(r'IG_USER_ID=.*', f'IG_USER_ID={me["id"]}', env)
    # Update IG_APP_SECRET if wrong
    env = re.sub(r'IG_APP_SECRET=.*', f'IG_APP_SECRET={IG_APP_SECRET}', env)

    with open(ENV_FILE, "w") as f:
        f.write(env)

    print(f"[4/4] .env updated: IG_ACCESS_TOKEN, IG_USER_ID={me['id']}, IG_APP_SECRET")
    print(f"\nDONE — Token valid for ~{int(expires)//86400} days (refresh before it expires)")

if __name__ == "__main__":
    main()
