/**
 * 登录状态上下文。
 *
 * 唯一职责：回答「现在是谁、能不能进应用」，并提供登录/注册/登出动作。
 * 令牌本身的持久化与续期在 `services/authSession` 与 `services/authApi`，
 * 这里不重复实现，只消费结果。
 */

import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import {
  authApi,
  hasStoredSession,
  onSessionExpired,
  parseUserAccount,
  type LoginInput,
  type RegisterInput,
  type UserAccount,
} from "../services/authApi";
import { readStoredUser, writeStoredUser } from "../services/authSession";
import { apiClient } from "../services/api";
import { AuthContext, type AuthContextValue } from "./authContext";

async function fetchCurrentUser(signal?: AbortSignal): Promise<UserAccount | null> {
  try {
    const raw = await apiClient.get<unknown>("/api/v1/me", { signal });
    const user = parseUserAccount(raw);
    writeStoredUser(user);
    return user;
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserAccount | null>(() =>
    hasStoredSession() ? readStoredUser<UserAccount>() : null,
  );
  const [ready, setReady] = useState(() => !hasStoredSession());

  const reload = useCallback(async () => {
    if (!hasStoredSession()) {
      setUser(null);
      setReady(true);
      return;
    }
    const current = await fetchCurrentUser();
    setUser(current);
    setReady(true);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    if (!hasStoredSession()) {
      setReady(true);
      return () => controller.abort();
    }
    fetchCurrentUser(controller.signal).then((current) => {
      if (!cancelled) {
        setUser(current);
        setReady(true);
      }
    });
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, []);

  useEffect(() => onSessionExpired(() => setUser(null)), []);

  const login = useCallback(async (input: LoginInput) => {
    const session = await authApi.login(input);
    setUser(session.user);
    setReady(true);
  }, []);

  const register = useCallback(async (input: RegisterInput) => {
    const session = await authApi.register(input);
    setUser(session.user);
    setReady(true);
  }, []);

  const logout = useCallback(async () => {
    await authApi.logout();
    setUser(null);
    setReady(true);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, ready, login, register, logout, reload }),
    [user, ready, login, register, logout, reload],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
