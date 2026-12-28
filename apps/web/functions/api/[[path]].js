const RUNTIME_CONFIG_URL =
  "https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json";
const FALLBACK_ORIGIN = "https://exactly-delivers-nav-bloom.trycloudflare.com";

function normalizeOrigin(value) {
  if (typeof value !== "string") {
    return "";
  }
  const trimmed = value.trim().replace(/\/+$/, "");
  if (!/^https?:\/\//i.test(trimmed)) {
    return "";
  }
  return trimmed;
}

async function resolveOrigin(env) {
  const configured = normalizeOrigin(env?.DDP_API_ORIGIN);
  if (configured) {
    return configured;
  }

  try {
    const response = await fetch(`${RUNTIME_CONFIG_URL}?v=${Date.now()}`, {
      cf: { cacheTtl: 60, cacheEverything: true },
      headers: { Accept: "application/json" },
    });
    if (response.ok) {
      const config = await response.json();
      const origin = normalizeOrigin(config?.serverOrigin);
      if (origin) {
        return origin;
      }
    }
  } catch {
    // 使用最近一次可部署的后端地址，避免 GitHub 短暂不可达时 API 立即中断。
  }
  return FALLBACK_ORIGIN;
}

function isProxyPath(pathname) {
  return pathname === "/health" || pathname.startsWith("/api/");
}

export async function onRequest(context) {
  const incoming = new URL(context.request.url);
  if (!isProxyPath(incoming.pathname)) {
    return new Response("Not Found", { status: 404 });
  }

  const origin = await resolveOrigin(context.env);
  const upstream = new URL(`${incoming.pathname}${incoming.search}`, origin);
  const headers = new Headers(context.request.headers);
  headers.delete("host");
  headers.delete("origin");

  const method = context.request.method.toUpperCase();
  const body = method === "GET" || method === "HEAD" ? undefined : context.request.body;
  const response = await fetch(
    new Request(upstream, {
      method,
      headers,
      body,
      redirect: "manual",
    }),
  );

  const responseHeaders = new Headers(response.headers);
  responseHeaders.set("cache-control", "no-store");
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers: responseHeaders,
  });
}
