import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  clearAccessToken,
  readAccessToken,
  readRefreshToken,
  storeAccessToken,
} from "./authToken";
import { readSession, writeSession } from "./authSession";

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

describe("访问令牌存储", () => {
  beforeEach(() => {
    // 会话持久化在 localStorage（跨浏览器会话保留，避免每次重新登录）。
    const storage = createStorage();
    vi.stubGlobal("localStorage", storage);
  });

  afterEach(() => {
    clearAccessToken();
    vi.unstubAllGlobals();
  });

  it("保存并读取去空白后的令牌", () => {
    const stored = storeAccessToken("  token-value  ");
    expect(stored).toBe("token-value");
    expect(readAccessToken()).toBe("token-value");
  });

  it("自动剥离粘贴时附带的 Bearer 前缀", () => {
    const stored = storeAccessToken("  Bearer   eyJ.test.sig  ");
    expect(stored).toBe("eyJ.test.sig");
    expect(readAccessToken()).toBe("eyJ.test.sig");
  });

  it("仅输入 Bearer 前缀而无实际令牌时不保存", () => {
    expect(storeAccessToken("Bearer   ")).toBeNull();
    expect(readAccessToken()).toBeNull();
  });

  it("空令牌不保存", () => {
    expect(storeAccessToken("   ")).toBeNull();
    expect(readAccessToken()).toBeNull();
  });

  it("清除后读取为 null", () => {
    storeAccessToken("token-value");
    clearAccessToken();
    expect(readAccessToken()).toBeNull();
  });

  it("手工令牌会清掉旧刷新令牌，避免用别人的会话续期", () => {
    writeSession({
      accessToken: "old-access",
      refreshToken: "old-refresh",
      expiresInSeconds: 3600,
    });
    expect(readRefreshToken()).toBe("old-refresh");

    storeAccessToken("manual-token");
    expect(readAccessToken()).toBe("manual-token");
    expect(readRefreshToken()).toBeNull();
  });

  it("写入会话时同时保存刷新令牌与到期时间", () => {
    writeSession({
      accessToken: "access-1",
      refreshToken: "refresh-1",
      expiresInSeconds: 600,
    });
    const session = readSession();
    expect(session?.accessToken).toBe("access-1");
    expect(session?.refreshToken).toBe("refresh-1");
    expect(session?.expiresAt).toBeGreaterThan(Date.now());
  });

  it("清除会话同时清掉刷新令牌与到期时间", () => {
    writeSession({ accessToken: "a", refreshToken: "r", expiresInSeconds: 60 });
    clearAccessToken();
    expect(readSession()).toBeNull();
    expect(readRefreshToken()).toBeNull();
  });
});
