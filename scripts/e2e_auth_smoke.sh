#!/usr/bin/env bash
# 注册/登录/CORS 端到端冒烟（打真实运行中的后端，不是 TestClient）。
#
# 为什么需要它：单元/API 测试用 TestClient + 内存库，覆盖不到「进程配置是否真的
# 生效」——例如环境变量名写错时，TestClient 照样全绿，但真实服务 registration_open=false。
#
# 用法：scripts/e2e_auth_smoke.sh [后端基址，默认 http://localhost:8000]
# 退出码：0 全部通过；1 有失败项。会创建一个 member 角色的测试账号（不删除）。
set -u

BASE="${1:-http://localhost:8000}"
ORIGIN="${DDP_SMOKE_ORIGIN:-https://ddp-web.pages.dev}"
ADMIN_EMAIL="${DDP_SMOKE_ADMIN_EMAIL:-}"
ADMIN_PASSWORD="${DDP_SMOKE_ADMIN_PASSWORD:-}"
EMAIL="smoke_$(date +%s)@ddp.local"
SMOKE_CREDENTIAL="${DDP_SMOKE_PASSWORD:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')}"
FAILED=0

check() { # 描述 期望状态码 实际状态码
  if [ "$2" = "$3" ]; then
    echo "PASS  $1 (HTTP $3)"
  else
    echo "FAIL  $1 (期望 $2, 实际 $3)"
    FAILED=1
  fi
}

code() { curl -s -m 15 -o /dev/null -w "%{http_code}" "$@"; }

# 注意：不要把 {"a":..,"b":..} 内联进命令行——bash 会对 {x,y} 做花括号展开，
# 把 JSON 拆成多个 -d 参数，后端只会看到残缺 JSON 并返回 422。必须先放进变量。
post_json() { # 路径 JSON
  local path="$1" body="$2"
  code -X POST "$BASE$path" -H 'Content-Type: application/json' --data-binary "$body"
}

# 1. 注册开关必须真的打开（env 变量名写错时这里会是 false）
OPEN=$(curl -s -m 15 "$BASE/api/v1/auth/config" | python3 -c "import sys,json; print(json.load(sys.stdin).get('registration_open'))" 2>/dev/null)
if [ "$OPEN" = "True" ]; then echo "PASS  registration_open=true"; else echo "FAIL  registration_open=$OPEN"; FAILED=1; fi

# 2. 弱密码被拒、合法注册成功、新账号可登录、错误密码 401
BODY_WEAK=$(printf '{"email":"%s","password":"%s","display_name":"smoke"}' "$EMAIL" "short1234")
BODY_REG=$(printf '{"email":"%s","password":"%s","display_name":"smoke"}' "$EMAIL" "$SMOKE_CREDENTIAL")
BODY_LOGIN=$(printf '{"email":"%s","password":"%s"}' "$EMAIL" "$SMOKE_CREDENTIAL")
BODY_BAD=$(printf '{"email":"%s","password":"%s"}' "$EMAIL" "Wrong#Password1")
check "弱密码注册被拒" 422 "$(post_json /api/v1/auth/register "$BODY_WEAK")"
check "合法注册" 201 "$(post_json /api/v1/auth/register "$BODY_REG")"
check "新账号登录" 200 "$(post_json /api/v1/auth/login "$BODY_LOGIN")"
check "错误密码被拒" 401 "$(post_json /api/v1/auth/login "$BODY_BAD")"

# 3. 管理员登录（凭据仅从环境变量读取，不写进仓库）
if [ -n "$ADMIN_EMAIL" ] && [ -n "$ADMIN_PASSWORD" ]; then
  BODY_ADMIN=$(printf '{"email":"%s","password":"%s"}' "$ADMIN_EMAIL" "$ADMIN_PASSWORD")
  check "管理员登录" 200 "$(post_json /api/v1/auth/login "$BODY_ADMIN")"
else
  echo "SKIP  管理员登录（未设置 DDP_SMOKE_ADMIN_EMAIL / DDP_SMOKE_ADMIN_PASSWORD）"
fi

# 4. CORS 预检必须放行前端来源（缺失时浏览器表现为「无法连接服务」）
ACAO=$(curl -s -m 15 -i -X OPTIONS "$BASE/api/v1/auth/login" -H "Origin: $ORIGIN" -H "Access-Control-Request-Method: POST" | tr -d '\r' | grep -i '^access-control-allow-origin:' | awk '{print $2}')
if [ "$ACAO" = "$ORIGIN" ]; then echo "PASS  CORS 放行 $ORIGIN"; else echo "FAIL  CORS 未放行 $ORIGIN (得到: '${ACAO}')"; FAILED=1; fi

[ "$FAILED" = "0" ] && echo "== 全部通过 ==" || echo "== 存在失败项 =="
exit "$FAILED"
