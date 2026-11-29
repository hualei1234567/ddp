/**
 * 登录闸门：未登录只渲染登录页，不加载任何业务路由。
 *
 * 为什么放在路由外层而不是每个页面各判一次：业务页面全部依赖
 * `Authorization` 头，未登录时逐个请求只会得到一串 401 与「加载失败」，
 * 用户看到的是坏页面而不是「请先登录」。集中拦截只有一个真实状态。
 */

import { Spin, Typography } from "antd";

import { useAuth } from "../auth/authContext";
import LoginPage from "../pages/auth/LoginPage";

export default function AuthGate({ children }: { children: React.ReactNode }) {
  const { user, ready } = useAuth();

  if (!ready) {
    return (
      <div className="ddp-auth-loading" role="status" aria-live="polite">
        <Spin size="large" />
        <Typography.Text type="secondary">正在校验登录状态…</Typography.Text>
      </div>
    );
  }

  if (user === null) {
    return <LoginPage />;
  }

  return <>{children}</>;
}
