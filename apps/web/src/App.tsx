import { App as AntApp, ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { BrowserRouter } from "react-router-dom";

import ErrorBoundary from "./app/ErrorBoundary";
import { antdTheme } from "./app/theme";
import { AuthProvider } from "./auth/AuthProvider";
import AuthGate from "./components/AuthGate";
import AppRoutes from "./routes";
import "./styles/tokens.css";

export default function App() {
  return (
    <ConfigProvider locale={zhCN} theme={antdTheme}>
      <AntApp>
        <BrowserRouter>
          <ErrorBoundary>
            {/* 登录闸门在路由之上：未登录时不加载任何业务页面，
                用户看到的是登录页而不是一串「加载失败」。 */}
            <AuthProvider>
              <AuthGate>
                <AppRoutes />
              </AuthGate>
            </AuthProvider>
          </ErrorBoundary>
        </BrowserRouter>
      </AntApp>
    </ConfigProvider>
  );
}
