"""Shared helpers for ingestion scripts: HTTP with retries and landing-zone writes."""

import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests


def new_run_id() -> str:
    """Unique ID for one pipeline run, e.g. 20261124T201500Z-3f9a1c."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def get_json(url, params=None, headers=None, retries=4):
    """GET a JSON endpoint with exponential backoff on 429 and 5xx errors."""
    delay = 5
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=60)
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            print(f"    network error ({exc}); retry {attempt}/{retries - 1} in {delay}s")
            time.sleep(delay)
            delay *= 2
            continue
        if resp.status_code == 200:
            return resp.json()
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
            wait = int(resp.headers.get("Retry-After", delay))
            print(f"    HTTP {resp.status_code}; retry {attempt}/{retries - 1} in {wait}s")
            time.sleep(wait)
            delay *= 2
            continue
        raise RuntimeError(f"HTTP {resp.status_code} from {url}: {resp.text[:200]}")


class LandingWriter:
    """Writes raw files to the landing zone: GCS bucket, or a local folder for testing."""

    def __init__(self, bucket_name=None, local_dir=None):
        if not bucket_name and not local_dir:
            raise ValueError("Provide a GCS bucket name or a local directory")
        self.local_dir = Path(local_dir) if local_dir else None
        self.bucket = None
        if bucket_name and not local_dir:
            from google.cloud import storage  # imported only when writing to GCS
            self.bucket = storage.Client().bucket(bucket_name)
            self.target = f"gs://{bucket_name}"
        else:
            self.target = str(self.local_dir)

    def write_json(self, path: str, data, retries: int = 4) -> str:
        body = json.dumps(data, indent=None)
        if self.bucket is not None:
            delay = 3
            for attempt in range(1, retries + 1):
                try:
                    self.bucket.blob(path).upload_from_string(
                        body, content_type="application/json")
                    break
                except Exception as exc:  # transient network/upload errors
                    if attempt == retries:
                        raise
                    print(f"    upload error ({str(exc)[:80]}); retry {attempt}/{retries - 1} in {delay}s")
                    time.sleep(delay)
                    delay *= 2
        else:
            out = self.local_dir / path
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(body)
        return f"{self.target}/{path}"
