/**
 * 后端 API 基址的运行时解析。
 *
 * 为什么不能只在构建期注入
 * ------------------------
 * 后端目前通过 Cloudflare Quick Tunnel 暴露，**每次重启都会拿到新域名**。
 * 把地址烤进 bundle（`VITE_API_BASE`）意味着每换一次域名就要重建并重新部署
 * 前端——历史上正是这样导致线上页面一直显示「加载失败」，而其实只是
 * 后端换了个域名。
 *
 * 解析优先级（前者覆盖后者）：
 * 1. 用户在页面上显式填写的覆盖值（localStorage）；
 * 2. 运行时配置 `runtime-config.json`（仓库 main 分支的公开文件，
 *    改一行 commit 即可切换地址，无需重建前端）；
 * 3. 构建期 `VITE_API_BASE`；
 * 4. 同源相对路径（`""`，适合反向代理同域部署）。
 *
 * 非敏感信息说明：该文件只包含公网 API 地址，不包含任何密钥。
 */

const OVERRIDE_KEY = "ddp.api_base_override";
const CACHE_KEY = "ddp.api_base_cache";

/** 仓库 main 分支上的运行时配置；仓库为公开仓库，可匿名读取。 */
export const RUNTIME_CONFIG_URL =
  "https://raw.githubusercontent.com/hualei1234567/ddp/main/apps/web/runtime-config.json";

const FETCH_TIMEOUT_MS = 2500;

function storage(): Storage | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

function readRaw(key: string): string | null {
  const store = storage();
  if (!store) {
    return null;
  }
  try {
    return store.getItem(key);
  } catch {
    return null;
  }
}

function writeRaw(key: string, value: string | null): void {
  const store = storage();
  if (!store) {
    return;
  }
  try {
    if (value === null) {
      store.removeItem(key);
    } else {
      store.setItem(key, value);
    }
  } catch {
    // 存储不可用时忽略：本次会话仍使用内存中的解析结果。
  }
}

export function normalizeApiBase(raw: string | null | undefined): string {
  if (!raw) {
    return "";
  }
  const value = raw.trim().replace(/\/+$/, "");
  if (value === "") {
    return "";
  }
  if (!/^https?:\/\//i.test(value)) {
    return "";
  }
  return value;
}

let resolvedBase: string | null = null;

/** 当前生效的 API 基址；空字符串表示同源相对路径。 */
export function currentApiBase(): string {
  if (resolvedBase !== null) {
    return resolvedBase;
  }
  const override = normalizeApiBase(readRaw(OVERRIDE_KEY));
  if (override) {
    resolvedBase = override;
    return resolvedBase;
  }
  resolvedBase = normalizeApiBase(import.meta.env.VITE_API_BASE);
  return resolvedBase;
}

/** 用户显式覆盖（传 null 表示恢复自动解析）。 */
export function setApiBaseOverride(raw: string | null): void {
  const normalized = normalizeApiBase(raw);
  writeRaw(OVERRIDE_KEY, normalized === "" ? null : normalized);
  resolvedBase = null;
}

export function hasApiBaseOverride(): boolean {
  return normalizeApiBase(readRaw(OVERRIDE_KEY)) !== "";
}

/**
 * 启动时拉取运行时配置。失败不阻塞启动：
 * 网络/代理异常时退回缓存值或构建期地址，页面至少还能显示登录页。
 */
export interface BootstrapOptions {
  /** 测试用：在 dev 构建下也走真实解析（生产路径）。 */
  allowInDev?: boolean;
}

export async function bootstrapApiBase(options: BootstrapOptions = {}): Promise<void> {
  if (hasApiBaseOverride()) {
    return;
  }
  // 先用上次成功解析的地址（stale-while-revalidate）：GitHub raw 有约 5 分钟
  // CDN 缓存，若每次都等网络往返，弱网下首屏会被拖住；缓存命中时立刻可用，
  // 下面的网络请求成功后再覆盖。
  const cached = normalizeApiBase(readRaw(CACHE_KEY));
  if (cached) {
    resolvedBase = cached;
  }
  // 本地开发与 E2E 本地栈必须用同源相对路径（vite 代理转发到本地后端）。
  // 若在这里读公网运行时常量，本地栈会把请求打到公网生产后端——身份与密钥
  // 都不匹配，表现为"页面一直停在登录页"（本地 E2E 实测踩到过）。
  if (
    !options.allowInDev &&
    (import.meta.env.DEV || import.meta.env.VITE_DISABLE_RUNTIME_CONFIG === "1")
  ) {
    return;
  }
  const controller =
    typeof AbortController === "undefined" ? null : new AbortController();
  const timer =
    controller === null
      ? null
      : setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(
      `${RUNTIME_CONFIG_URL}?v=${Math.floor(Date.now() / 60000)}`,
      {
        cache: "no-store",
        signal: controller?.signal,
        headers: { Accept: "application/json" },
      },
    );
    if (!response.ok) {
      return;
    }
    const data: unknown = await response.json();
    const candidate =
      data !== null && typeof data === "object"
        ? normalizeApiBase((data as { apiBase?: unknown }).apiBase as string | undefined)
        : "";
    if (candidate) {
      resolvedBase = candidate;
      writeRaw(CACHE_KEY, candidate);
    }
  } catch {
    // 网络/代理异常：保留已解析的缓存值（上面可能已设置），不要清空。
    if (resolvedBase === null) {
      const fallback = normalizeApiBase(readRaw(CACHE_KEY));
      if (fallback) {
        resolvedBase = fallback;
      }
    }
  } finally {
    if (timer !== null) {
      clearTimeout(timer);
    }
  }
}
