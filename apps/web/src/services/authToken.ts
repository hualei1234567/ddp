/**
 * 访问令牌读写（兼容既有调用方）。
 *
 * 实际存储已迁到 `authSession.ts`：它同时保存刷新令牌与到期时间，支撑
 * 「不用每次输入」的自动续期。本模块只暴露单令牌视角的薄封装，
 * 使 `api.ts` / 旧登录抽屉不必感知会话结构。
 */

import {
  clearSession,
  readSession,
  writeSession,
} from "./authSession";

export function readAccessToken(): string | null {
  return readSession()?.accessToken ?? null;
}

export function readRefreshToken(): string | null {
  return readSession()?.refreshToken ?? null;
}

export function normalizeBearerToken(raw: string): string {
  return raw
    .trim()
    .replace(/^bearer(?:\s+|$)/i, "")
    .trim();
}

/**
 * 保存手工粘贴的外部签发令牌。
 *
 * 手工令牌没有对应的刷新令牌——清除旧刷新令牌是**必须**的，否则自动续期
 * 会拿一个属于别人的刷新令牌把会话换成一个不同的身份。
 */
export function storeAccessToken(token: string): string | null {
  const trimmed = normalizeBearerToken(token);
  if (trimmed === "") {
    return null;
  }
  clearSession();
  writeSession({ accessToken: trimmed, refreshToken: null, expiresInSeconds: null });
  return trimmed;
}

export function clearAccessToken(): void {
  clearSession();
}
