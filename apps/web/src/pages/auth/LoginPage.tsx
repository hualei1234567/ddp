/**
 * 登录 / 注册页。
 *
 * 与旧的「粘贴 Bearer JWT」抽屉的区别：这里是面向最终用户的正式入口，
 * 只需邮箱 + 密码；令牌由服务端签发并在浏览器持久化，用户不必每次输入。
 * 运维仍可在登录页底部展开「使用运维令牌」手工粘贴外部签发的 JWT。
 */

import {
  Alert,
  Button,
  Card,
  Collapse,
  Divider,
  Form,
  Input,
  Space,
  Tabs,
  Typography,
} from "antd";
import { useEffect, useState } from "react";

import { useAuth } from "../../auth/authContext";
import { authApi, type AuthConfig } from "../../services/authApi";
import { ApiError } from "../../services/api";
import { currentApiBase, hasApiBaseOverride, setApiBaseOverride } from "../../services/apiBase";
import { storeAccessToken } from "../../services/authToken";
import { identityApi } from "../../services/identity";

type Mode = "login" | "register" | "token";

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    return error.message;
  }
  const base = currentApiBase() || "默认后端地址";
  if (error instanceof TypeError || (error instanceof Error && /fetch|network|failed/i.test(error.message))) {
    return `无法连接后端服务（当前目标：${base}）。请确认后端已启动，或展开下方「连接设置（后端地址）」修改为 http://localhost:8000 / 清空以恢复默认。`;
  }
  if (error instanceof Error && error.message) {
    return `${error.message}（当前后端：${base}）`;
  }
  return `无法连接后端服务（当前目标：${base}），请检查网络或展开下方「连接设置」核对后端地址。`;
}

export default function LoginPage() {
  const { login, register, reload } = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tokenDraft, setTokenDraft] = useState("");
  const [apiDraft, setApiDraft] = useState(() => currentApiBase());

  useEffect(() => {
    const controller = new AbortController();
    authApi
      .getConfig({ signal: controller.signal })
      .then(setConfig)
      .catch(() => setConfig(null));
    return () => controller.abort();
  }, []);

  const run = async (action: () => Promise<void>) => {
    setSubmitting(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSubmitting(false);
    }
  };

  const loginForm = (
    <Form
      layout="vertical"
      requiredMark={false}
      onFinish={(values: { email: string; password: string }) =>
        run(() => login(values))
      }
    >
      <Form.Item
        label="邮箱"
        name="email"
        rules={[{ required: true, message: "请输入邮箱" }]}
      >
        <Input autoComplete="username" placeholder="you@example.com" />
      </Form.Item>
      <Form.Item
        label="密码"
        name="password"
        rules={[
          { required: true, message: "请输入密码" },
          { min: 10, message: "密码至少需要 10 个字符" },
        ]}
      >
        <Input.Password autoComplete="current-password" placeholder="至少 10 个字符" />
      </Form.Item>
      <Button type="primary" htmlType="submit" block loading={submitting}>
        登录
      </Button>
    </Form>
  );

  const registerForm = (
    <Form
      layout="vertical"
      requiredMark={false}
      onFinish={(values: {
        email: string;
        password: string;
        display_name: string;
        bootstrap_token?: string;
      }) => run(() => register(values))}
    >
      {config?.bootstrap_required ? (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="首次初始化"
          description="系统尚未创建任何账号，第一个注册的账号将成为平台管理员。"
        />
      ) : null}
      <Form.Item
        label="显示名称"
        name="display_name"
        rules={[{ required: true, message: "请输入显示名称" }]}
      >
        <Input placeholder="张三" />
      </Form.Item>
      <Form.Item
        label="邮箱"
        name="email"
        rules={[{ required: true, message: "请输入邮箱" }]}
      >
        <Input autoComplete="username" placeholder="you@example.com" />
      </Form.Item>
      <Form.Item
        label="密码"
        name="password"
        rules={[{ required: true, message: "请输入密码" }]}
      >
        <Input.Password autoComplete="new-password" placeholder="至少 10 个字符" />
      </Form.Item>
      {config?.bootstrap_token_required ? (
        <Form.Item label="引导令牌" name="bootstrap_token">
          <Input.Password placeholder="部署时配置的初始化令牌" />
        </Form.Item>
      ) : null}
      <Button type="primary" htmlType="submit" block loading={submitting}>
        注册并登录
      </Button>
    </Form>
  );

  const tokenForm = (
    <Space direction="vertical" size={8} style={{ width: "100%" }}>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
        供运维使用：粘贴服务端签发的 HS256 JWT（可带{" "}
        <Typography.Text code>Bearer </Typography.Text> 前缀）。
      </Typography.Paragraph>
      <Input.TextArea
        rows={4}
        aria-label="运维令牌"
        value={tokenDraft}
        placeholder="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
        onChange={(event) => setTokenDraft(event.target.value)}
      />
      <Button
        block
        loading={submitting}
        onClick={() =>
          run(async () => {
            if (!storeAccessToken(tokenDraft)) {
              throw new Error("请输入有效的令牌");
            }
            await identityApi.getCurrentUser();
            await reload();
          })
        }
      >
        验证并使用该令牌
      </Button>
    </Space>
  );

  const items = [
    { key: "login", label: "账号登录", children: loginForm },
    { key: "register", label: "注册账号", children: registerForm },
    { key: "token", label: "运维令牌", children: tokenForm },
  ];

  return (
    <div className="ddp-login">
      <Card className="ddp-login-card">
        <Space direction="vertical" size={4} style={{ width: "100%" }}>
          <Typography.Title level={3} style={{ marginBottom: 0 }}>
            DDP 具身智能数据平台
          </Typography.Title>
          <Typography.Text type="secondary">
            采集 · 标注 · 数据集 · 模型闭环
          </Typography.Text>
        </Space>
        <Divider style={{ margin: "20px 0 12px" }} />
        {error ? (
          <Alert type="error" showIcon message={error} style={{ marginBottom: 12 }} />
        ) : null}
        <Tabs
          activeKey={mode}
          items={items}
          onChange={(key) => {
            setMode(key as Mode);
            setError(null);
          }}
        />
        <Divider style={{ margin: "4px 0 8px" }} />
        <Collapse
          ghost
          size="small"
          items={[
            {
              key: "connection",
              label: (
                <Typography.Text type="secondary">
                  连接设置（后端地址）
                  {hasApiBaseOverride() ? " · 已手动指定" : ""}
                </Typography.Text>
              ),
              children: (
                <Space direction="vertical" size={8} style={{ width: "100%" }}>
                  <Typography.Text type="secondary">
                    后端换域名后页面会连不上。此处可直接指定当前地址；
                    留空则恢复自动解析。
                  </Typography.Text>
                  <Input
                    aria-label="后端地址"
                    value={apiDraft}
                    placeholder="https://xxx.trycloudflare.com"
                    onChange={(event) => setApiDraft(event.target.value)}
                  />
                  <Button
                    size="small"
                    onClick={() => {
                      setApiBaseOverride(apiDraft);
                      window.location.reload();
                    }}
                  >
                    保存并重新加载
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
