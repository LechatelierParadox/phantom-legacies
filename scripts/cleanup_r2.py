#!/usr/bin/env python3
"""cleanup_r2.py — Delete old R2 objects (renders + carousel slides).

Usage:
    python3 cleanup_r2.py [--days 14] [--dry-run]

Deletes objects in phantom-media bucket older than N days.
Only targets ephemeral prefixes: renders/ and carousel/.
"""
import os, sys, argparse, json
from datetime import datetime, timezone, timedelta

EPHEMERAL_PREFIXES = ("renders/", "carousel/")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=14, help="Delete objects older than N days")
    parser.add_argument("--dry-run", action="store_true", help="List but do not delete")
    args = parser.parse_args()

    # Load env
    env_path = os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
    env = {}
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    env[k] = v.strip().strip('"').strip("'")

    access_key = env.get("R2_ACCESS_KEY_ID", "")
    secret_key = env.get("R2_SECRET_ACCESS_KEY", "")
    endpoint = env.get("R2_ENDPOINT", "")
    bucket = "phantom-media"

    if not all([access_key, secret_key, endpoint]):
        print("[cleanup_r2] Missing R2 credentials, skipping")
        sys.exit(0)

    try:
        import boto3
    except ImportError:
        print("[cleanup_r2] boto3 not installed, skipping")
        sys.exit(0)

    s3 = boto3.client("s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto",
    )

    cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
    deleted = 0
    total_size = 0

    # Paginate through all objects
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            modified = obj["LastModified"]
            size = obj["Size"]

            # Only delete from ephemeral prefixes (renders/, carousel/)
            # Everything else (legal/, brand-assets/, root files) is permanent
            if not key.startswith(EPHEMERAL_PREFIXES):
                continue

            if modified < cutoff:
                if args.dry_run:
                    print(f"  [dry-run] Would delete: {key} ({size} bytes, {modified:%Y-%m-%d})")
                else:
                    s3.delete_object(Bucket=bucket, Key=key)
                    deleted += 1
                    total_size += size

    if deleted > 0:
        mb = total_size / (1024 * 1024)
        print(f"[cleanup_r2] Deleted {deleted} object(s), freed {mb:.1f} MB")
    elif not args.dry_run:
        print(f"[cleanup_r2] Nothing to delete (cutoff: {cutoff:%Y-%m-%d})")

    # Output JSON for pipeline compatibility
    print(json.dumps({"deleted": deleted, "total_size": total_size, "days": args.days}))

if __name__ == "__main__":
    main()
