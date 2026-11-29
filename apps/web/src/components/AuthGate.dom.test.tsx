/**
 * 登录闸门组件测试：未登录只显示登录页，已登录才渲染业务路由。
 *
 * 这里用真实的 `AuthProvider` + 假 `fetch`，覆盖三条真实状态：
 * 1. 无会话 → 登录页（不渲染业务内容）；
 * 2. 有会话且 `/me` 成功 → 业务内容；
 * 3. 有会话但 `/me` 失败 → 退回登录页（不显示坏页面）。
 */

import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "../auth/AuthProvider";
import { clearSession, writeSession } from "../services/authSession";
import AuthGate from "./AuthGate";

const USER = {
  user_id: "01960000-0000-7000-8000-000000000001",
  display_name: "张三",
  email: "zhangsan@ddp.local",
  platform_role: "member",
  status: "ACTIVE",
  last_login_at: null,
  created_at: "2026-11-29T00:00:00Z",
  version: 1,
};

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
    headers: { "Content-Type": "application/json", "X-Request-Id": "req" },
  });
}

function renderGate() {
  return render(
    <AuthProvider>
      <AuthGate>
        <div data-testid="business">业务页面</div>
      </AuthGate>
    </AuthProvider>,
  );
}

describe("AuthGate", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", createStorage());
    clearSession();
  });

  afterEach(() => {
    clearSession();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("无会话时只显示登录页，不渲染业务内容", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse(200, {
          registration_open: false,
          bootstrap_required: false,
          bootstrap_token_required: false,
        }),
      ),
    );

    renderGate();

    await waitFor(() => expect(screen.getByText("账号登录")).toBeTruthy());
    expect(screen.queryByTestId("business")).toBeNull();
  });

  it("有会话且 /me 成功时渲染业务内容", async () => {
    writeSession({ accessToken: "token", refreshToken: "refresh", expiresInSeconds: 600 });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.includes("/api/v1/me")
          ? jsonResponse(200, USER)
          : jsonResponse(200, { registration_open: false }),
      ),
    );

    renderGate();

    await waitFor(() => expect(screen.getByTestId("business")).toBeTruthy());
  });

  it("会话失效时退回登录页", async () => {
    writeSession({ accessToken: "token", refreshToken: null, expiresInSeconds: 600 });
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.includes("/api/v1/me")
          ? jsonResponse(401, { error: { code: "not_authenticated", message: "无效" } })
          : jsonResponse(200, { registration_open: false }),
      ),
    );

    renderGate();

    await waitFor(() => expect(screen.getByText("账号登录")).toBeTruthy());
    expect(screen.queryByTestId("business")).toBeNull();
  });
});
