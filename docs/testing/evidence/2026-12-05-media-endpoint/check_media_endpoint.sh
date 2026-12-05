#!/usr/bin/env bash
# 只读媒体端点门禁。不会创建/更新/删除 DDP 业务数据，也不会重启隧道。
set -u

CONFIG_URL="${1:-https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json}"
CANONICAL_URL="${DDP_CANONICAL_API_URL:-https://api.ddp.online}"
MEDIA_URL="${DDP_MEDIA_URL:-}"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

fail=0
not_run=0

say() { printf '%s\n' "$*"; }
pass() { say "PASS: $*"; }
warn() { say "BLOCKED/FAIL: $*"; fail=1; }
notrun() { say "NOT RUN: $*"; not_run=1; }

if ! curl -fsSL --max-time 20 "$CONFIG_URL" -o "$TMP_DIR/runtime-config.json"; then
  warn "运行时配置不可读取: $CONFIG_URL"
  exit 1
fi

API_BASE="$(python3 - "$TMP_DIR/runtime-config.json" <<'PY'
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding='utf-8'))
    value = data.get('apiBase')
    if not isinstance(value, str) or not value.strip():
        raise ValueError('apiBase 缺失或为空')
    print(value.rstrip('/'))
except Exception as exc:
    print(f'配置解析失败: {exc}', file=sys.stderr)
    raise SystemExit(2)
PY
)" || { warn "运行时配置不是有效 JSON 或缺少 apiBase"; exit 1; }

python3 - "$API_BASE" <<'PY'
from urllib.parse import urlparse
import sys
u = urlparse(sys.argv[1])
if u.scheme != 'https':
    raise SystemExit('apiBase 必须使用 HTTPS')
host = (u.hostname or '').lower()
if host in {'localhost', '127.0.0.1', '::1'} or host.endswith('.localhost'):
    raise SystemExit('apiBase 不得指向 loopback')
PY
if [ "$?" -ne 0 ]; then
  warn "apiBase 非公网 HTTPS 或指向 loopback: $API_BASE"
else
  host="$(python3 -c 'from urllib.parse import urlparse; import sys; print(urlparse(sys.argv[1]).hostname or "")' "$API_BASE")"
  case "$host" in
    *.trycloudflare.com) warn "apiBase 为 Quick Tunnel 临时地址（仅演示/应急，不得作为稳定发布证据）: $host" ;;
    *) pass "apiBase 为非 loopback HTTPS: $host" ;;
  esac
fi

probe_json() {
  path="$1"
  output="$TMP_DIR/$(echo "$path" | tr '/?' '__').json"
  status="$(curl -sS -o "$output" -w '%{http_code}' --max-time 20 "$API_BASE$path" || true)"
  if [ "$status" != "200" ]; then
    warn "$path 返回 HTTP $status"
    return
  fi
  if ! python3 - "$output" "$path" <<'PY'
import json, sys
try:
    json.load(open(sys.argv[1], encoding='utf-8'))
except Exception as exc:
    raise SystemExit(f'{sys.argv[2]} 非 JSON: {exc}')
PY
  then
    warn "$path 响应不可解析"
  else
    pass "$path 返回 HTTP 200 且 JSON 可解析"
  fi
}

probe_json /health
probe_json /api/v1/platform/meta
probe_json /openapi.json

health_env="$(python3 - "$TMP_DIR/_health.json" <<'PY'
import json, sys
try:
    print(json.load(open(sys.argv[1], encoding='utf-8')).get('env', 'MISSING'))
except Exception:
    print('MISSING')
PY
)"
case "$health_env" in
  staging|production|demo) pass "/health env=${health_env} 与公网运行语义一致" ;;
  *) warn "/health env=${health_env}；公网 Quick Tunnel 不得暴露 local 或未知环境" ;;
esac

canonical_status="$(curl -sS -o "$TMP_DIR/canonical-body" -w '%{http_code}' --max-time 20 "$CANONICAL_URL/health" || true)"
if [ "$canonical_status" = "200" ]; then
  pass "正式 API 入口可达: $CANONICAL_URL/health"
else
  warn "正式 API 入口不可达或非 200: $CANONICAL_URL/health (HTTP $canonical_status)"
fi

if [ -n "$MEDIA_URL" ]; then
  media_headers="$TMP_DIR/media-headers"
  media_status="$(curl -sS -L -D "$media_headers" -o /dev/null -w '%{http_code}' --max-time 30 -H 'Range: bytes=0-1023' "$MEDIA_URL" || true)"
  media_type="$(python3 - "$media_headers" <<'PY'
import sys
value = ''
try:
    for line in open(sys.argv[1], errors='replace'):
        if line.lower().startswith('content-type:'):
            value = line.split(':', 1)[1].strip().split(';', 1)[0].lower()
except FileNotFoundError:
    pass
print(value)
PY
)"
  if [ "$media_status" = "200" ] || [ "$media_status" = "206" ]; then
    case "$media_type" in
      video/*|audio/*) pass "媒体 Range 请求 HTTP $media_status，Content-Type=$media_type" ;;
      *) warn "媒体 Content-Type 非音视频: $media_type (HTTP $media_status)" ;;
    esac
  else
    warn "媒体 Range 请求不可读: HTTP $media_status"
  fi
else
  notrun '未提供 DDP_MEDIA_URL；需要授权的真实预签名 URL 才能验证 HEAD/GET/Range/过期。'
fi

if [ "$fail" -ne 0 ]; then
  say "结论: BLOCKED/FAIL（存在必须修复的公网入口或环境标识问题）"
  exit 1
fi
if [ "$not_run" -ne 0 ]; then
  say "结论: PARTIAL（基础端点通过，但媒体字节验证未执行）"
  exit 2
fi
say "结论: PASS（端点与媒体检查均通过；仍需保存响应与字节证据）"
exit 0
