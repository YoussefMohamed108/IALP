"""Private Supabase file persistence; local paths are an expendable cache.

The Python API must authorize a course/chat before calling restore_upload.
No signed/public URLs or backend credentials are returned to the browser.
"""
import hashlib
import logging
import os
from pathlib import PurePosixPath
import re
import uuid
from urllib.parse import quote

import httpx
from fastapi import HTTPException
from .config import settings

logger = logging.getLogger(__name__)


def cloud_storage_enabled():
    return os.getenv("IALP_STORAGE_PROVIDER", "local") == "supabase"


def upload_path(key):
    path = PurePosixPath(key)
    if not key or "\\" in key or path.is_absolute() or any(part in {"", ".", ".."} for part in key.split("/")):
        raise HTTPException(422, "Invalid stored file reference")
    root = settings.storage_dir.resolve()
    target = (root / key).resolve()
    if not target.is_relative_to(root):
        raise HTTPException(422, "Invalid stored file reference")
    return target


def _connection():
    origin = os.getenv("SUPABASE_URL", "").rstrip("/")
    key = os.getenv("SUPABASE_SECRET_KEY", "")
    bucket = os.getenv("IALP_SUPABASE_BUCKET", "ialp-files")
    if not re.fullmatch(r"https://[a-z0-9-]+\.supabase\.co", origin) or not re.fullmatch(r"[a-z0-9-]{1,63}", bucket) or not key.startswith("sb_secret_"):
        raise HTTPException(503, "Configure the backend Supabase URL, secret key and private bucket before uploading files.")
    return f"{origin}/storage/v1/object/{bucket}", {"apikey": key}


def persist_upload(key, path, mime_type):
    if not cloud_storage_enabled():
        return
    base, headers = _connection()
    headers = {**headers, "Content-Type": mime_type, "Content-Length": str(path.stat().st_size), "x-upsert": "false"}
    try:
        with path.open("rb") as file, httpx.Client(timeout=90, trust_env=False) as client:
            response = client.post(f"{base}/{quote(key, safe='/')}", headers=headers,
                                   content=iter(lambda: file.read(1024 * 1024), b""))
        if response.status_code >= 400:
            raise HTTPException(503, "The private file store rejected the upload. Check backend storage configuration.")
    except httpx.HTTPError:
        raise HTTPException(503, "The private file store is unreachable. The upload was not saved.") from None


def restore_upload(key, checksum=None):
    target = upload_path(key)
    if target.is_file():
        return target
    if not cloud_storage_enabled():
        raise HTTPException(410, "Stored material is unavailable")
    base, headers = _connection()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(f".{uuid.uuid4().hex}.part")
    try:
        # /object/authenticated is required for private bucket downloads.
        origin, bucket = base.rsplit("/", 1)
        url = f"{origin}/authenticated/{bucket}/{quote(key, safe='/')}"
        with httpx.Client(timeout=90, trust_env=False) as client, client.stream("GET", url, headers=headers) as response:
            if response.status_code == 404:
                raise HTTPException(410, "Stored material is unavailable")
            if response.status_code >= 400:
                raise HTTPException(503, "The private file store is temporarily unavailable")
            digest = hashlib.sha256()
            size = 0
            with temporary.open("xb") as file:
                for chunk in response.iter_bytes(1024 * 1024):
                    size += len(chunk)
                    if size > settings.max_upload_mb * 1024 * 1024:
                        raise HTTPException(422, "Stored file exceeds the allowed size")
                    digest.update(chunk)
                    file.write(chunk)
            if checksum and digest.hexdigest() != checksum:
                raise HTTPException(422, "Stored file failed its integrity check")
        temporary.replace(target)
        return target
    except httpx.HTTPError:
        raise HTTPException(503, "The private file store is unreachable") from None
    finally:
        temporary.unlink(missing_ok=True)


def signed_download_url(key, filename, expires_in=120):
    """Short-lived link for one authorized download (Vercel cannot stream >4.5 MB).

    Only call after the API has checked the user's course access.
    """
    upload_path(key)  # Same key validation as local files.
    base, headers = _connection()
    origin, bucket = base.rsplit("/", 1)
    try:
        with httpx.Client(timeout=20, trust_env=False) as client:
            response = client.post(f"{origin}/sign/{bucket}/{quote(key, safe='/')}", headers=headers,
                                   json={"expiresIn": int(expires_in)})
        if response.status_code == 404:
            raise HTTPException(410, "Stored material is unavailable")
        if response.status_code >= 400:
            raise HTTPException(503, "The private file store is temporarily unavailable")
        signed = response.json().get("signedURL") or response.json().get("signedUrl") or ""
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "The private file store is unreachable") from None
    if not signed.startswith("/"):
        raise HTTPException(503, "The private file store returned an unexpected link")
    storage_origin = origin.removesuffix("/object")
    separator = "&" if "?" in signed else "?"
    return f"{storage_origin}{signed}{separator}download={quote(filename or 'course-material')}"


def discard_upload(key):
    """Remove failed/uncommitted uploads. A cleanup outage must not mask the original error."""
    upload_path(key).unlink(missing_ok=True)
    if not cloud_storage_enabled():
        return
    try:
        base, headers = _connection()
        with httpx.Client(timeout=15, trust_env=False) as client:
            response = client.request("DELETE", base, headers=headers, json={"prefixes": [key]})
        if response.status_code >= 400:
            logger.warning("Private upload cleanup failed; backend storage review required")
    except (httpx.HTTPError, HTTPException):
        logger.warning("Private upload cleanup unavailable; backend storage review required")
