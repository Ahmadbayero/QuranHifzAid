"""Cloudflare R2 presigned URL generator for correction audio clips.

Uses the S3-compatible API to generate time-limited URLs so the bucket
stays private — no public access needed.

Required env vars:
    R2_ACCOUNT_ID
    R2_ACCESS_KEY_ID
    R2_SECRET_ACCESS_KEY
    R2_BUCKET (default: corrections-versebyverse)
    R2_S3_ENDPOINT (derived from R2_ACCOUNT_ID if not set)
"""
import os
from functools import lru_cache

R2_ACCOUNT_ID = os.environ.get("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY_ID = os.environ.get("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.environ.get("R2_SECRET_ACCESS_KEY", "")
R2_BUCKET = os.environ.get("R2_BUCKET", "corrections-versebyverse")
R2_S3_ENDPOINT = os.environ.get(
    "R2_S3_ENDPOINT",
    f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com" if R2_ACCOUNT_ID else "",
)

_presigned_expiry = int(os.environ.get("R2_PRESIGNED_EXPIRY", "3600"))


@lru_cache(maxsize=1)
def _client():
    if not (R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY and R2_S3_ENDPOINT):
        return None
    import boto3
    return boto3.client(
        "s3",
        endpoint_url=R2_S3_ENDPOINT,
        aws_access_key_id=R2_ACCESS_KEY_ID,
        aws_secret_access_key=R2_SECRET_ACCESS_KEY,
        region_name="auto",
    )


def presigned_url(key: str, expires: int | None = None) -> str | None:
    """Generate a presigned URL for an R2 object, or None if R2 is not configured."""
    c = _client()
    if c is None:
        return None
    return c.generate_presigned_url(
        "get_object",
        Params={"Bucket": R2_BUCKET, "Key": key},
        ExpiresIn=expires or _presigned_expiry,
    )


def correction_clip_url(surah: int, ayah: int, word_index: int) -> str | None:
    """Presigned URL for the correction clip covering the given word index."""
    rng = correction_clip_word_range(surah, ayah, word_index)
    if rng is None:
        return presigned_url(f"{surah:03d}{ayah:03d}_000.wav")
    return presigned_url(rng[2])


def correction_clip_word_range(surah: int, ayah: int, word_index: int) -> tuple[int, int, str] | None:
    """Return (word_start_index, word_end_index, file) for the clip covering
    the given word, or None if no manifest is available."""
    import json
    from pathlib import Path

    manifest_path = Path(__file__).resolve().parent.parent / "data" / "word_timings.json"
    if not manifest_path.exists():
        return None
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = manifest.get("entries", {}).get(f"{surah}:{ayah}")
    if not entry or "clips" not in entry:
        return None
    for clip_info in entry["clips"]:
        if clip_info["word_start_index"] <= word_index <= clip_info["word_end_index"]:
            return clip_info["word_start_index"], clip_info["word_end_index"], clip_info["file"]
    return None
