/**
 * 登录状态上下文的声明与读取钩子。
 *
 * 单独成文件的原因：`react-refresh/only-export-components` 要求组件文件
 * 只导出组件；Provider 与 hook 混在一个文件会让热更新退化为整页刷新。
 */

import { createContext, useContext } from "react";

import type { LoginInput, RegisterInput, UserAccount } from "../services/authApi";

export interface AuthContextValue {
  user: UserAccount | null;
  /** 首次身份校验是否完成；false 时不应渲染登录页，否则会闪。 */
  ready: boolean;
  login: (input: LoginInput) => Promise<void>;
  register: (input: RegisterInput) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (context === null) {
    throw new Error("useAuth 必须在 AuthProvider 内使用");
  }
  return context;
}
