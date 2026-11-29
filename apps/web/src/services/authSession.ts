/**
 * 登录会话的浏览器端持久化。
 *
 * 为什么是 localStorage 而不是 httpOnly Cookie：前端部署在 Cloudflare Pages
 * （`*.pages.dev`），后端走独立的 Quick Tunnel 域名，二者**跨站**。跨站
 * httpOnly Cookie 需要 `SameSite=None; Secure`，会被 Safari / 隐私模式 / 第三方
 * Cookie 拦截策略直接丢弃——登录会「看起来成功、下一次请求又掉线」。因此
 * 采用「短寿命访问令牌 + 长期刷新令牌」并存在 localStorage：
 * 访问令牌默认 60 分钟，刷新令牌 30 天且每次使用都轮换。
 *
 * 风险与缓解：localStorage 可被 XSS 读取。缓解手段是 CSP、React 默认转义、
 * 不渲染不可信 HTML，以及刷新令牌的**复用检测**——令牌一旦被别处使用，
 * 原持有者的整族令牌立即失效，异常可被发现。
 */

const KEYS = {
  access: "ddp.access_token",
  refresh: "ddp.refresh_token",
  expiresAt: "ddp.access_expires_at",
  user: "ddp.auth_user",
} as const;

export interface StoredSession {
  accessToken: string;
  refreshToken: string | null;
  /** 访问令牌到期时间（epoch ms）；未知时为 null。 */
  expiresAt: number | null;
}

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
    const value = store.getItem(key);
    return value && value.trim() !== "" ? value.trim() : null;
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
    if (value === null || value === "") {
      store.removeItem(key);
    } else {
      store.setItem(key, value);
    }
  } catch {
    // 存储被禁用（隐私模式 / 配额）时静默降级：本次会话仍可用内存中的状态。
  }
}

export function readSession(): StoredSession | null {
  const accessToken = readRaw(KEYS.access);
  if (!accessToken) {
    return null;
  }
  const rawExpires = readRaw(KEYS.expiresAt);
  const parsedExpires = rawExpires ? Number(rawExpires) : Number.NaN;
  return {
    accessToken,
    refreshToken: readRaw(KEYS.refresh),
    expiresAt: Number.isFinite(parsedExpires) ? parsedExpires : null,
  };
}

export function writeSession(session: {
  accessToken: string;
  refreshToken?: string | null;
  expiresInSeconds?: number | null;
}): void {
  const access = session.accessToken.trim();
  if (!access) {
    clearSession();
    return;
  }
  writeRaw(KEYS.access, access);
  writeRaw(
    KEYS.refresh,
    session.refreshToken === undefined ? readRaw(KEYS.refresh) : session.refreshToken,
  );
  if (typeof session.expiresInSeconds === "number" && session.expiresInSeconds > 0) {
    writeRaw(KEYS.expiresAt, String(Date.now() + session.expiresInSeconds * 1000));
  } else if (session.expiresInSeconds === null) {
    writeRaw(KEYS.expiresAt, null);
  }
}

export function clearSession(): void {
  for (const key of Object.values(KEYS)) {
    writeRaw(key, null);
  }
}

export function readStoredUser<T>(): T | null {
  const raw = readRaw(KEYS.user);
  if (!raw) {
    return null;
  }
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function writeStoredUser(user: unknown): void {
  writeRaw(KEYS.user, user ? JSON.stringify(user) : null);
}

/** 访问令牌是否临近过期（默认提前 60 秒刷新，避免请求途中过期）。 */
export function isAccessTokenStale(session: StoredSession | null, skewMs = 60_000): boolean {
  if (!session || session.expiresAt === null) {
    return false;
  }
  return Date.now() + skewMs >= session.expiresAt;
}
