#!/usr/bin/env python3
"""Bulk upload correction audio files to Cloudflare R2.

The R2 dashboard caps bulk uploads at 100 files. This script uploads
an entire directory (default: corrections/) to R2 using the S3-compatible
API, with concurrent uploads and resume support (skips files already
present in the bucket).

Credentials are read from api/.env (same file the app API uses) or from
real environment variables.

Usage:
    python scripts/upload_to_r2.py                          # upload corrections/
    python scripts/upload_to_r2.py --dir corrections        # explicit dir
    python scripts/upload_to_r2.py --dir 000_versebyverse   # upload MP3 fallbacks
    python scripts/upload_to_r2.py --prefix corrections/    # upload under a key prefix
    python scripts/upload_to_r2.py --workers 16            # parallel uploads
    python scripts/upload_to_r2.py --force                 # re-upload even if exists
    python scripts/upload_to_r2.py --dry-run               # list what would upload
"""
import argparse
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / "api" / ".env"


def load_env_file(path: Path) -> dict[str, str]:
    """Minimal .env parser — no python-dotenv dependency needed."""
    env = {}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip("'").strip('"')
        env[key] = val
    return env


def get_r2_config() -> dict[str, str]:
    env = load_env_file(ENV_FILE)
    # Real env vars take precedence over .env file
    for key in ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_S3_ENDPOINT"):
        if os.environ.get(key):
            env[key] = os.environ[key]

    account_id = env.get("R2_ACCOUNT_ID", "")
    if not account_id:
        sys.exit("ERROR: R2_ACCOUNT_ID not found in api/.env or environment")

    return {
        "access_key": env.get("R2_ACCESS_KEY_ID", ""),
        "secret_key": env.get("R2_SECRET_ACCESS_KEY", ""),
        "bucket": env.get("R2_BUCKET", "corrections-versebyverse"),
        "endpoint": env.get(
            "R2_S3_ENDPOINT",
            f"https://{account_id}.r2.cloudflarestorage.com",
        ),
    }


def make_client(cfg: dict):
    import boto3
    return boto3.client(
        "s3",
        endpoint_url=cfg["endpoint"],
        aws_access_key_id=cfg["access_key"],
        aws_secret_access_key=cfg["secret_key"],
        region_name="auto",
    )


def object_exists(client, bucket: str, key: str) -> bool:
    """Check if an object already exists in the bucket (for resume support)."""
    try:
        client.head_object(Bucket=bucket, Key=key)
        return True
    except Exception:
        return False


def upload_one(client, bucket: str, local_path: Path, key: str, force: bool, dry_run: bool) -> tuple[str, str]:
    """Upload a single file. Returns (key, status)."""
    if dry_run:
        return key, "DRY-RUN"
    if not force and object_exists(client, bucket, key):
        return key, "SKIP"
    client.upload_file(str(local_path), bucket, key)
    return key, "OK"


def main():
    parser = argparse.ArgumentParser(description="Bulk upload files to Cloudflare R2")
    parser.add_argument("--dir", default="corrections", help="Local directory to upload (default: corrections)")
    parser.add_argument("--prefix", default="", help="Key prefix in R2 (default: flat, filenames only)")
    parser.add_argument("--workers", type=int, default=8, help="Concurrent upload threads (default: 8)")
    parser.add_argument("--start", default="", help="Only upload files with names >= this (e.g. 034001_000.wav)")
    parser.add_argument("--end", default="", help="Only upload files with names <= this (e.g. 051060_000.wav)")
    parser.add_argument("--force", action="store_true", help="Re-upload even if file exists in R2")
    parser.add_argument("--dry-run", action="store_true", help="List files without uploading")
    args = parser.parse_args()

    local_dir = ROOT / args.dir
    if not local_dir.is_dir():
        sys.exit(f"ERROR: directory not found: {local_dir}")

    files = sorted(f for f in local_dir.iterdir() if f.is_file())
    if args.start:
        files = [f for f in files if f.name >= args.start]
    if args.end:
        files = [f for f in files if f.name <= args.end]
    if not files:
        sys.exit(f"ERROR: no files in {local_dir} matching the given range")

    print(f"Directory:  {local_dir}")
    print(f"Files:      {len(files)}")
    print(f"Prefix:     '{args.prefix}'")
    print(f"Workers:    {args.workers}")
    print(f"Force:      {args.force}")
    print(f"Bucket:     (from api/.env)")
    print()

    if args.dry_run:
        for f in files:
            key = f"{args.prefix}{f.name}" if args.prefix else f.name
            print(f"  DRY-RUN  {key}")
        print(f"\n{len(files)} files would be uploaded.")
        return

    cfg = get_r2_config()
    print(f"Bucket:     {cfg['bucket']}")
    print(f"Endpoint:   {cfg['endpoint']}")
    print()

    client = make_client(cfg)

    ok = skip = fail = 0
    start = time.time()

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {}
        for f in files:
            key = f"{args.prefix}{f.name}" if args.prefix else f.name
            fut = pool.submit(upload_one, client, cfg["bucket"], f, key, args.force, args.dry_run)
            futures[fut] = key

        for i, fut in enumerate(as_completed(futures), 1):
            key = futures[fut]
            try:
                _key, status = fut.result()
                if status == "OK":
                    ok += 1
                elif status == "SKIP":
                    skip += 1
                else:
                    skip += 1
                print(f"  [{i}/{len(files)}] {status:8s} {key}")
            except Exception as e:
                fail += 1
                print(f"  [{i}/{len(files)}] FAIL      {key} — {e}")

    elapsed = time.time() - start
    print()
    print(f"Done in {elapsed:.1f}s")
    print(f"  Uploaded: {ok}")
    print(f"  Skipped:  {skip}")
    print(f"  Failed:   {fail}")
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
