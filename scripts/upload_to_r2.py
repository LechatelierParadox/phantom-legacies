#!/usr/bin/env python3
"""upload_to_r2.py — Upload files to Cloudflare R2 for public access.
Usage: python3 upload_to_r2.py --file /path/to/file --key renders/file.mp4
Returns JSON: {"url": "https://...r2.dev/renders/file.mp4"}
Requires: R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_PUBLIC_URL, R2_BUCKET in env
"""
import os, sys, json, argparse, mimetypes
from pathlib import Path

# Load .env
env_file = Path(os.environ.get("ENV_FILE", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")))
if env_file.exists():
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

R2_ACCESS_KEY_ID = os.environ.get('R2_ACCESS_KEY_ID')
R2_SECRET_ACCESS_KEY = os.environ.get('R2_SECRET_ACCESS_KEY')
R2_ENDPOINT = os.environ.get('R2_ENDPOINT')  # https://<account-id>.r2.cloudflarestorage.com
R2_PUBLIC_URL = os.environ.get('R2_PUBLIC_URL')  # https://pub-xxx.r2.dev
R2_BUCKET = os.environ.get('R2_BUCKET', 'phantom-media')


def upload_file(local_path, key):
    """Upload a file to R2 and return the public URL."""
    import boto3
    from botocore.config import Config

    s3 = boto3.client('s3',
        endpoint_url=R2_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        config=Config(signature_version='s3v4'),
        region_name='auto',
    )

    content_type = mimetypes.guess_type(local_path)[0] or 'application/octet-stream'
    file_size = os.path.getsize(local_path)

    print(f"[upload_to_r2] Uploading {local_path} → {key} ({file_size} bytes, {content_type})",
          file=sys.stderr, flush=True)

    s3.upload_file(
        local_path, R2_BUCKET, key,
        ExtraArgs={'ContentType': content_type},
    )

    public_url = f"{R2_PUBLIC_URL.rstrip('/')}/{key}"
    print(f"[upload_to_r2] Done: {public_url}", file=sys.stderr, flush=True)
    return public_url


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--file', required=True, help='Local file path to upload')
    parser.add_argument('--key', required=True, help='R2 object key (e.g., renders/file.mp4)')
    args = parser.parse_args()

    if not all([R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_PUBLIC_URL]):
        print(json.dumps({'error': 'R2 credentials not configured (need R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ENDPOINT, R2_PUBLIC_URL)'}))
        sys.exit(1)

    if not os.path.exists(args.file):
        print(json.dumps({'error': f'File not found: {args.file}'}))
        sys.exit(1)

    try:
        url = upload_file(args.file, args.key)
        print(json.dumps({'status': 'ok', 'url': url, 'key': args.key}))
    except Exception as e:
        print(f"[upload_to_r2] Failed: {e}", file=sys.stderr, flush=True)
        print(json.dumps({'error': str(e)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
