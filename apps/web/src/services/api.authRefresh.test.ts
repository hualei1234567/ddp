/**
 * 401 自动续期：访问令牌过期时用刷新令牌换一次并重试**一次**。
 *
 * 这是「不要每次都输入令牌」的核心机制——任何页面在访问令牌过期后
 * 都不应把用户踢回登录页，而应静默续期。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiClient, setUnauthorizedHandler } from "./api";
import { clearSession, writeSession } from "./authSession";

function createStorage(): Storage {
  const data = new Map<string, string>();
  return {
    get length() {
      return data.size;
    },
    clear: () => data.clear(),
    getItem: (key: string) => data.get(key) ?? null,
    key: (index: number) => Array.from(data.keys())[index] ?? null,
    removeItem: (key: string) => {
      data.delete(key);
    },
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
  };
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "X-Request-Id": "req-1" },
  });
}

describe("ApiClient 401 自动续期", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", createStorage());
    clearSession();
  });

  afterEach(() => {
    setUnauthorizedHandler(null);
    clearSession();
    vi.unstubAllGlobals();
  });

  it("首次 401 后换新令牌并重试一次", async () => {
    writeSession({ accessToken: "stale-token", refreshToken: "refresh-1" });
    const seenAuth: string[] = [];
    const fetchImpl = vi.fn(async (_url: string, init?: RequestInit) => {
      const headers = (init?.headers ?? {}) as Record<string, string>;
      seenAuth.push(headers.Authorization ?? "");
      if (seenAuth.length === 1) {
        return jsonResponse(401, { error: { code: "not_authenticated", message: "过期" } });
      }
      return jsonResponse(200, { ok: true });
    });

    setUnauthorizedHandler(async () => {
      writeSession({ accessToken: "fresh-token", refreshToken: "refresh-2" });
      return true;
    });

    const client = new ApiClient({ baseUrl: "http://api", fetchImpl: fetchImpl as never });
    const body = await client.get<{ ok: boolean }>("/api/v1/things");

    expect(body).toEqual({ ok: true });
    expect(seenAuth).toEqual(["Bearer stale-token", "Bearer fresh-token"]);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  it("续期失败时不重试，原样抛出 401", async () => {
    writeSession({ accessToken: "stale-token", refreshToken: "refresh-1" });
    const fetchImpl = vi.fn(async () =>
      jsonResponse(401, { error: { code: "not_authenticated", message: "过期" } }),
    );
    setUnauthorizedHandler(async () => false);

    const client = new ApiClient({ baseUrl: "http://api", fetchImpl: fetchImpl as never });
    await expect(client.get("/api/v1/things")).rejects.toMatchObject({ status: 401 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("skipAuthRefresh 的请求不触发续期（刷新请求自身不能递归）", async () => {
    const handler = vi.fn(async () => true);
    setUnauthorizedHandler(handler);
    const fetchImpl = vi.fn(async () =>
      jsonResponse(401, { error: { code: "refresh_token_invalid", message: "无效" } }),
    );

    const client = new ApiClient({ baseUrl: "http://api", fetchImpl: fetchImpl as never });
    await expect(
      client.request("/api/v1/auth/refresh", { method: "POST", skipAuthRefresh: true }),
    ).rejects.toMatchObject({ status: 401 });
    expect(handler).not.toHaveBeenCalled();
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });
});
