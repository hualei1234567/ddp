import { describe, expect, it } from "vitest";

import {
  parseAuthConfig,
  parseAuthSession,
  parseUserAccount,
  parseUserAccountPage,
} from "./authApi";

const USER = {
  user_id: "01960000-0000-7000-8000-000000000001",
  display_name: "张三",
  email: "zhangsan@ddp.local",
  platform_role: "admin",
  status: "ACTIVE",
  last_login_at: null,
  created_at: "2026-11-29T00:00:00Z",
  version: 1,
};

describe("认证响应解析", () => {
  it("解析完整账号", () => {
    expect(parseUserAccount(USER)).toEqual(USER);
  });

  it("历史外部签发账号允许没有邮箱", () => {
    const parsed = parseUserAccount({ ...USER, email: null, platform_role: "member" });
    expect(parsed.email).toBeNull();
    expect(parsed.platform_role).toBe("member");
  });

  it("未知平台角色一律失败，不降级为成员", () => {
    expect(() => parseUserAccount({ ...USER, platform_role: "superuser" })).toThrow();
  });

  it("未知账号状态一律失败", () => {
    expect(() => parseUserAccount({ ...USER, status: "PENDING" })).toThrow();
  });

  it("解析会话载荷", () => {
    const parsed = parseAuthSession({
      access_token: "a",
      token_type: "Bearer",
      expires_in: 3600,
      refresh_token: "r",
      refresh_expires_in: 2592000,
      user: USER,
    });
    expect(parsed.user.display_name).toBe("张三");
    expect(parsed.expires_in).toBe(3600);
  });

  it("注册配置只认布尔真值", () => {
    expect(
      parseAuthConfig({
        registration_open: true,
        bootstrap_required: false,
        bootstrap_token_required: false,
      }),
    ).toEqual({
      registration_open: true,
      bootstrap_required: false,
      bootstrap_token_required: false,
    });
  });

  it("账号分页解析 items 与游标", () => {
    const page = parseUserAccountPage({ items: [USER], next_cursor: "abc" });
    expect(page.items).toHaveLength(1);
    expect(page.next_cursor).toBe("abc");
  });

  it("items 不是数组时失败", () => {
    expect(() => parseUserAccountPage({ items: null })).toThrow();
  });
});
