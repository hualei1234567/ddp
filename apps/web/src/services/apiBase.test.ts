/**
 * 运行时 API 基址解析：优先级、缓存与失败降级。
 *
 * 为什么值得单测：这条链路决定了"页面能不能连上后端"，而它的三种输入
 * （用户覆盖 / 运行时配置 / 构建期变量）都来自浏览器外部，无法在组件测试里
 * 稳定复现。这里用假 fetch 与假 storage 覆盖全部分支。
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  bootstrapApiBase,
  currentApiBase,
  hasApiBaseOverride,
  normalizeApiBase,
  setApiBaseOverride,
} from "./apiBase";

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
    headers: { "Content-Type": "application/json" },
  });
}

describe("normalizeApiBase", () => {
  it("去掉尾部斜杠并拒绝非 http(s)", () => {
    expect(normalizeApiBase("https://a.example.com/")).toBe("https://a.example.com");
    expect(normalizeApiBase("  https://a.example.com//  ")).toBe("https://a.example.com");
    expect(normalizeApiBase("ftp://a.example.com")).toBe("");
    expect(normalizeApiBase("")).toBe("");
    expect(normalizeApiBase(null)).toBe("");
  });
});

describe("运行时 API 基址", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", createStorage());
    vi.stubGlobal("fetch", vi.fn(async () => jsonResponse(200, {})));
    setApiBaseOverride(null);
  });

  afterEach(() => {
    setApiBaseOverride(null);
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("用户覆盖优先于运行时配置", async () => {
    setApiBaseOverride("https://manual.example.com");
    expect(hasApiBaseOverride()).toBe(true);

    const fetchMock = vi.fn(async () => jsonResponse(200, { apiBase: "https://remote.example.com" }));
    vi.stubGlobal("fetch", fetchMock);
    await bootstrapApiBase({ allowInDev: true });

    expect(currentApiBase()).toBe("https://manual.example.com");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("运行时配置覆盖构建期地址并写入缓存", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse(200, { apiBase: "https://tunnel.example.com/" })),
    );

    await bootstrapApiBase({ allowInDev: true });
    expect(currentApiBase()).toBe("https://tunnel.example.com");
    expect(localStorage.getItem("ddp.api_base_cache")).toBe("https://tunnel.example.com");
  });

  it("网络失败时退回缓存地址，页面仍可打开", async () => {
    localStorage.setItem("ddp.api_base_cache", "https://cached.example.com");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new Error("network down");
      }),
    );

    await bootstrapApiBase({ allowInDev: true });
    expect(currentApiBase()).toBe("https://cached.example.com");
  });

  it("运行时配置非法（非 http）时不采用", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => jsonResponse(200, { apiBase: "javascript:alert(1)" })),
    );

    await bootstrapApiBase({ allowInDev: true });
    // 未采用非法值；无构建期地址时退化为同源相对路径。
    expect(currentApiBase()).toBe("");
  });

  it("清除覆盖后恢复自动解析", () => {
    setApiBaseOverride("https://manual.example.com");
    expect(currentApiBase()).toBe("https://manual.example.com");
    setApiBaseOverride(null);
    expect(hasApiBaseOverride()).toBe(false);
  });
});
