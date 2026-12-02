#!/usr/bin/env bash
# 一键将本机 Docker (ddp-postgres + ddp-minio) 数据迁移至云端 PostgreSQL + Cloudflare R2
# 用法：
#   set -a && source .env.cloud && set +a
#   bash scripts/migrate_local_to_cloud.sh          # 真实执行
#   bash scripts/migrate_local_to_cloud.sh --dry-run # 仅预演检查

set -euo pipefail

DRY_RUN=false
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=true
fi

: "${DDP_DATABASE_URL:?请先在 .env.cloud 设置 DDP_DATABASE_URL}"
: "${DDP_S3_ENDPOINT:?请先在 .env.cloud 设置 DDP_S3_ENDPOINT}"
: "${DDP_S3_BUCKET:?请先在 .env.cloud 设置 DDP_S3_BUCKET}"
: "${DDP_S3_ACCESS_KEY:?请先在 .env.cloud 设置 DDP_S3_ACCESS_KEY}"
: "${DDP_S3_SECRET_KEY:?请先在 .env.cloud 设置 DDP_S3_SECRET_KEY}"

# 转换为 libpq 可识别的 postgresql:// 格式
TARGET_PG_URL="${DDP_DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
DUMP_FILE="/tmp/ddp_local_migration_$(date +%Y%m%d_%H%M%S).dump"

echo "==> 1. 导出本机 ddp-postgres 数据到 $DUMP_FILE"
if [[ "$DRY_RUN" == "true" ]]; then
  echo "[DRY-RUN] docker exec ddp-postgres pg_dump -U ddp -Fc ddp > $DUMP_FILE"
else
  docker exec ddp-postgres pg_dump -U ddp -Fc --no-owner --no-acl ddp > "$DUMP_FILE"
  echo "    导出完成：$(ls -lh "$DUMP_FILE" | awk '{print $5}')"
fi

echo "==> 2. 恢复到云端 PostgreSQL"
if [[ "$DRY_RUN" == "true" ]]; then
  echo "[DRY-RUN] pg_restore --clean --if-exists --no-owner --no-acl -d <TARGET_PG_URL> $DUMP_FILE"
else
  docker exec -i ddp-postgres pg_restore --clean --if-exists --no-owner --no-acl -d "$TARGET_PG_URL" < "$DUMP_FILE"
  echo "    云端 PostgreSQL 恢复完成"
fi

echo "==> 3. 同步本机 MinIO ($DDP_S3_BUCKET) 对象到 Cloudflare R2 ($DDP_S3_ENDPOINT)"
if [[ "$DRY_RUN" == "true" ]]; then
  echo "[DRY-RUN] 将遍历本机 http://localhost:9000/$DDP_S3_BUCKET 并幂等上传至 R2"
else
  backend/.venv/bin/python - <<'PY'
import os, boto3
from botocore.config import Config

bucket = os.environ["DDP_S3_BUCKET"]
src = boto3.client(
    "s3",
    endpoint_url="http://localhost:9000",
    aws_access_key_id="minioadmin",
    aws_secret_access_key="minioadmin",
    region_name="us-east-1",
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
)
dst = boto3.client(
    "s3",
    endpoint_url=os.environ["DDP_S3_ENDPOINT"],
    aws_access_key_id=os.environ["DDP_S3_ACCESS_KEY"],
    aws_secret_access_key=os.environ["DDP_S3_SECRET_KEY"],
    region_name=os.environ.get("DDP_S3_REGION", "auto"),
    config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
)
paginator = src.get_paginator("list_objects_v2")
count = 0
for page in paginator.paginate(Bucket=bucket):
    for obj in page.get("Contents", []):
        key = obj["Key"]
        body = src.get_object(Bucket=bucket, Key=key)["Body"].read()
        dst.put_object(Bucket=bucket, Key=key, Body=body)
        count += 1
print(f"    已同步 {count} 个对象至 Cloudflare R2")
PY
fi

echo "==> 完成！接下来用 .env.cloud 启动 ddp-api 即可多端共享同一云端数据。"
