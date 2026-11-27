"""Arsip raw berdasarkan SHA-256, dengan dukungan arsip lokal yang sudah ada."""

import hashlib
import json
import os
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from uuid import uuid4


class RawStorageError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def minio_client():
    from minio import Minio
    from urllib3 import PoolManager, Timeout

    return Minio(os.environ["NHG_MINIO_ENDPOINT"],
                 access_key=os.environ["NHG_MINIO_ACCESS_KEY"],
                 secret_key=os.environ["NHG_MINIO_SECRET_KEY"],
                 secure=os.getenv("NHG_MINIO_TLS") == "true",
                 region="us-east-1",
                 http_client=PoolManager(timeout=Timeout(connect=5, read=30), retries=False))


def write_raw(key, content):
    endpoint = os.getenv("NHG_MINIO_ENDPOINT")
    if not endpoint:
        path = Path("data/raw") / key
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            temporary = path.with_name(f"{uuid4()}.part")
            try:
                temporary.write_bytes(content)
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        return str(path)

    bucket = os.getenv("NHG_MINIO_BUCKET", "nhg-raw")
    try:
        from minio.error import S3Error

        client = minio_client()
        try:
            client.stat_object(bucket, key)
        except S3Error as exc:
            if exc.code not in {"NoSuchKey", "NoSuchObject"}:
                raise
            client.put_object(bucket, key, BytesIO(content), len(content))
    except Exception as exc:
        raise RawStorageError(f"MinIO gagal mengarsipkan s3://{bucket}/{key}: {exc}") from exc
    return f"s3://{bucket}/{key}"


def read_raw(location, checksum, byte_size):
    try:
        if location.startswith("s3://"):
            bucket, key = location[5:].split("/", 1)
            response = minio_client().get_object(bucket, key)
            try:
                content = response.read()
            finally:
                response.close()
                response.release_conn()
        else:
            content = Path(location).read_bytes()
    except Exception as exc:
        raise RawStorageError(f"Arsip raw gagal dibaca: {location}: {exc}") from exc
    if len(content) != byte_size or hashlib.sha256(content).hexdigest() != checksum:
        raise RawStorageError(f"Checksum atau ukuran arsip raw tidak cocok: {location}")
    return content


def write_manifest(key, manifest):
    write_raw(key, json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8"))


def archive_raw(source_name, filename, content, provenance):
    checksum = hashlib.sha256(content).hexdigest()
    prefix = f"{source_name}/{checksum}"
    location = write_raw(f"{prefix}/{filename}", content)
    read_raw(location, checksum, len(content))
    manifest = {"source_name": source_name, "sha256": checksum, "byte_size": len(content),
                "raw_path": location, "ingested_at": datetime.now(timezone.utc).isoformat(), **provenance}
    write_manifest(f"{prefix}/manifest.json", manifest)
    return manifest
