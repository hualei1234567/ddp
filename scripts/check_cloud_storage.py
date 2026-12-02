#!/usr/bin/env python3
"""探测云托管 PostgreSQL 与 Cloudflare R2 连通性（零残留读写探活）。

用法：
  set -a && source .env.cloud && set +a
  backend/.venv/bin/python scripts/check_cloud_storage.py
"""

from __future__ import annotations

import os
import sys
from uuid import uuid4

import boto3
from botocore.config import Config
from sqlalchemy import create_engine, text


def check_postgres() -> None:
    url = os.environ.get("DDP_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("缺少环境变量 DDP_DATABASE_URL")
    engine = create_engine(url, pool_pre_ping=True)
    with engine.connect() as conn:
        ver = conn.execute(text("SELECT version()")).scalar()
    print(f"[OK] PostgreSQL 连通成功：{str(ver)[:60]}")


def check_r2() -> None:
    endpoint = os.environ.get("DDP_S3_ENDPOINT", "").strip()
    region = os.environ.get("DDP_S3_REGION", "auto").strip()
    bucket = os.environ.get("DDP_S3_BUCKET", "").strip()
    ak = os.environ.get("DDP_S3_ACCESS_KEY", "").strip()
    sk = os.environ.get("DDP_S3_SECRET_KEY", "").strip()
    if not all([endpoint, bucket, ak, sk]):
        raise RuntimeError("缺少 DDP_S3_ENDPOINT / DDP_S3_BUCKET / DDP_S3_ACCESS_KEY / DDP_S3_SECRET_KEY")

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=ak,
        aws_secret_access_key=sk,
        region_name=region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    probe_key = f"_ddp_health_probe/{uuid4()}.txt"
    payload = b"ddp-r2-probe-ok"
    client.put_object(Bucket=bucket, Key=probe_key, Body=payload)
    got = client.get_object(Bucket=bucket, Key=probe_key)["Body"].read()
    assert got == payload, "R2 回读内容不一致"
    client.delete_object(Bucket=bucket, Key=probe_key)
    print(f"[OK] Cloudflare R2 读写删探活成功：endpoint={endpoint} bucket={bucket}")


def main() -> int:
    try:
        check_postgres()
        check_r2()
        return 0
    except Exception as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
