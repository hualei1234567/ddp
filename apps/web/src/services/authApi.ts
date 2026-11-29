/**
 * 账号认证与用户管理接口（`/api/v1/auth/*`、`/api/v1/users/*`）。
 *
 * 会话材料由本模块统一落盘（`authSession`），并注册「401 自动续期」处理器：
 * 任意请求遇到 401 时，`ApiClient` 会调用这里换一次新访问令牌并重试一次。
 * 续期是**单飞**的——并发的多个 401 只会触发一次刷新，避免轮换竞态把
 * 刷新令牌族自己打死。
 */

import { ApiError, apiClient } from "./api";
import { setUnauthorizedHandler } from "./api";
import {
  clearSession,
  readSession,
  writeSession,
  writeStoredUser,
} from "./authSession";
import { readRefreshToken } from "./authToken";
import { asRecord, readEnum, readInteger, readOptionalString, readString, readUuid } from "./validation";

export const PLATFORM_ROLE_VALUES = ["member", "admin"] as const;
export const ACCOUNT_STATUS_VALUES = ["ACTIVE", "DISABLED"] as const;

export type PlatformRole = (typeof PLATFORM_ROLE_VALUES)[number];
export type AccountStatus = (typeof ACCOUNT_STATUS_VALUES)[number];

export interface UserAccount {
  user_id: string;
  display_name: string;
  email: string | null;
  platform_role: PlatformRole;
  status: AccountStatus;
  last_login_at: string | null;
  created_at: string;
  version: number;
}

export interface AuthSessionPayload {
  access_token: string;
  token_type: string;
  expires_in: number;
  refresh_token: string;
  refresh_expires_in: number;
  user: UserAccount;
}

export interface AuthConfig {
  registration_open: boolean;
  bootstrap_required: boolean;
  bootstrap_token_required: boolean;
}

export function parseUserAccount(value: unknown): UserAccount {
  const record = asRecord(value, "账号");
  return {
    user_id: readUuid(record, "user_id", "账号.user_id"),
    display_name: readString(record, "display_name", "账号.display_name"),
    email: readOptionalString(record, "email", "账号.email"),
    platform_role: readEnum(record, "platform_role", "账号.platform_role", PLATFORM_ROLE_VALUES),
    status: readEnum(record, "status", "账号.status", ACCOUNT_STATUS_VALUES),
    last_login_at: readOptionalString(record, "last_login_at", "账号.last_login_at"),
    created_at: readString(record, "created_at", "账号.created_at"),
    version: readInteger(record, "version", "账号.version"),
  };
}

export function parseAuthSession(value: unknown): AuthSessionPayload {
  const record = asRecord(value, "登录会话");
  return {
    access_token: readString(record, "access_token", "登录会话.access_token"),
    token_type: readString(record, "token_type", "登录会话.token_type"),
    expires_in: readInteger(record, "expires_in", "登录会话.expires_in"),
    refresh_token: readString(record, "refresh_token", "登录会话.refresh_token"),
    refresh_expires_in: readInteger(
      record,
      "refresh_expires_in",
      "登录会话.refresh_expires_in",
    ),
    user: parseUserAccount(record.user),
  };
}

export function parseAuthConfig(value: unknown): AuthConfig {
  const record = asRecord(value, "注册配置");
  return {
    registration_open: record.registration_open === true,
    bootstrap_required: record.bootstrap_required === true,
    bootstrap_token_required: record.bootstrap_token_required === true,
  };
}

function persist(session: AuthSessionPayload): AuthSessionPayload {
  writeSession({
    accessToken: session.access_token,
    refreshToken: session.refresh_token,
    expiresInSeconds: session.expires_in,
  });
  writeStoredUser(session.user);
  return session;
}

export interface LoginInput {
  email: string;
  password: string;
}

export interface RegisterInput extends LoginInput {
  display_name: string;
  bootstrap_token?: string;
}

export const authApi = {
  getConfig: (options: { signal?: AbortSignal } = {}): Promise<AuthConfig> =>
    apiClient.get("/api/v1/auth/config", { ...options, validate: parseAuthConfig }),

  login: async (input: LoginInput): Promise<AuthSessionPayload> =>
    persist(
      await apiClient.request("/api/v1/auth/login", {
        method: "POST",
        body: input,
        validate: parseAuthSession,
      }),
    ),

  register: async (input: RegisterInput): Promise<AuthSessionPayload> =>
    persist(
      await apiClient.request("/api/v1/auth/register", {
        method: "POST",
        body: input,
        validate: parseAuthSession,
      }),
    ),

  logout: async (): Promise<void> => {
    const refreshToken = readRefreshToken();
    clearSession();
    if (!refreshToken) {
      return;
    }
    try {
      await apiClient.request("/api/v1/auth/logout", {
        method: "POST",
        body: { refresh_token: refreshToken },
        skipAuthRefresh: true,
      });
    } catch {
      // 本地会话已清除；服务端吊销失败不应把用户卡在登录页。
    }
  },

  changePassword: (
    currentPassword: string,
    newPassword: string,
  ): Promise<void> =>
    apiClient.request("/api/v1/auth/password", {
      method: "POST",
      body: { current_password: currentPassword, new_password: newPassword },
    }),
};

const sessionExpiredListeners = new Set<() => void>();

/**
 * 订阅"会话已失效"事件：刷新令牌也不行时触发，UI 据此回到登录页。
 * 返回取消订阅函数。
 */
export function onSessionExpired(listener: () => void): () => void {
  sessionExpiredListeners.add(listener);
  return () => {
    sessionExpiredListeners.delete(listener);
  };
}

function notifySessionExpired(): void {
  for (const listener of [...sessionExpiredListeners]) {
    listener();
  }
}

let refreshInFlight: Promise<boolean> | null = null;

async function refreshAccessToken(): Promise<boolean> {
  const refreshToken = readRefreshToken();
  if (!refreshToken) {
    return false;
  }
  try {
    const session = await apiClient.request("/api/v1/auth/refresh", {
      method: "POST",
      body: { refresh_token: refreshToken },
      validate: parseAuthSession,
      skipAuthRefresh: true,
    });
    persist(session);
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      // 刷新令牌无效/被复用：整族已被服务端吊销，本地会话必须清掉，
      // 并通知 UI 回到登录页（否则页面会一直显示 401 错误）。
      clearSession();
      notifySessionExpired();
    }
    return false;
  }
}

/** 单飞续期：并发 401 共享同一次刷新。 */
export function refreshOnce(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = refreshAccessToken().finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}

export function hasStoredSession(): boolean {
  return readSession() !== null;
}

setUnauthorizedHandler(refreshOnce);

export interface UserAccountPage {
  items: UserAccount[];
  next_cursor: string | null;
}

export function parseUserAccountPage(value: unknown): UserAccountPage {
  const record = asRecord(value, "账号分页");
  const rawItems = record.items;
  if (!Array.isArray(rawItems)) {
    throw new Error("账号分页.items 必须是数组");
  }
  return {
    items: rawItems.map(parseUserAccount),
    next_cursor: readOptionalString(record, "next_cursor", "账号分页.next_cursor"),
  };
}

export interface CreateUserInput {
  email: string;
  password: string;
  display_name: string;
  platform_role: PlatformRole;
}

export interface PatchUserInput {
  display_name?: string;
  platform_role?: PlatformRole;
  status?: AccountStatus;
}

/** 平台管理员账号管理（仅 admin 可调用；服务端强制校验）。 */
export const userAdminApi = {
  list: (
    query: { status?: AccountStatus; cursor?: string | null; limit?: number } = {},
    options: { signal?: AbortSignal } = {},
  ): Promise<UserAccountPage> =>
    apiClient.get("/api/v1/users", {
      ...options,
      query: {
        status: query.status,
        cursor: query.cursor ?? undefined,
        limit: query.limit,
      },
      validate: parseUserAccountPage,
    }),

  create: (input: CreateUserInput): Promise<UserAccount> =>
    apiClient.request("/api/v1/users", {
      method: "POST",
      body: input,
      validate: parseUserAccount,
    }),

  patch: (userId: string, input: PatchUserInput, version: number): Promise<UserAccount> =>
    apiClient.request(`/api/v1/users/${userId}`, {
      method: "PATCH",
      body: input,
      headers: { "If-Match": `"${version}"` },
      validate: parseUserAccount,
    }),

  resetPassword: (userId: string, newPassword: string): Promise<void> =>
    apiClient.request(`/api/v1/users/${userId}/password-reset`, {
      method: "POST",
      body: { new_password: newPassword },
    }),
};
