import { createHmac } from "node:crypto";

import { defineConfig, devices } from "@playwright/test";

/**
 * DDP 前端关键路径 E2E（DDP-V21-N8-007）。
 *
 * 设计约束：
 * - **官方方案**：只使用 `@playwright/test`，不自研浏览器驱动；
 * - **无环境显式跳过**：未提供 `DDP_E2E_BASE_URL` 时，`e2e/run.mjs`
 *   会打印 `SKIPPED: 未提供 DDP_E2E_BASE_URL` 并退出 0；直接调用
 *   `playwright test` 时，各 spec 通过 `test.skip` 标记为 skipped
 *   （Playwright 报告里是 skipped，不是 passed，不会被误当成通过）；
 * - **不写死凭据**：身份由 `DDP_E2E_USER_ID` + 本地栈的 `DDP_E2E_JWT_SECRET`
 *   签出一枚短寿命 JWT，写入浏览器 `localStorage`（登录闸门读这里），
 *   同时注入 `X-User-Id` 供直接 API 调用走本地 Header 认证。
 *   两者只在 local + loopback 后端被接受。
 *
 * 启动方式见 `scripts/e2e/README.md`。
 */
const baseURL = process.env.DDP_E2E_BASE_URL?.trim() ?? "";
const userId = process.env.DDP_E2E_USER_ID?.trim() ?? "";

/**
 * 默认身份令牌：V61-AUTH 之后前端登录闸门读 `localStorage` 里的访问令牌，
 * 只注入 `X-User-Id` 已经进不去业务页。这里为全部用例预置一枚有效 JWT，
 * 需要切换身份的用例再调用 `e2e/support.ts` 的 `loginAs` 覆盖。
 */
function defaultStorageState(): object | undefined {
  if (!userId || !baseURL) {
    return undefined;
  }
  const secret =
    process.env.DDP_E2E_JWT_SECRET?.trim() || "replace-me-in-production";
  const now = Math.floor(Date.now() / 1000);
  const encode = (value: string) =>
    Buffer.from(value, "utf8").toString("base64url");
  const header = encode(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const body = encode(
    JSON.stringify({
      sub: userId,
      platform_role: "member",
      iss: process.env.DDP_E2E_JWT_ISSUER?.trim() || "ddp",
      aud: process.env.DDP_E2E_JWT_AUDIENCE?.trim() || "ddp-api",
      iat: now,
      exp: now + 3600,
    }),
  );
  const signature = createHmac("sha256", secret)
    .update(`${header}.${body}`)
    .digest("base64url");
  return {
    cookies: [],
    origins: [
      {
        origin: new URL(baseURL).origin,
        localStorage: [
          { name: "ddp.access_token", value: `${header}.${body}.${signature}` },
        ],
      },
    ],
  };
}

const storageState = defaultStorageState();

export default defineConfig({
  testDir: "./e2e",
  // 关键路径串行执行：三条路径共享同一份种子数据，并行会互相干扰。
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  // 本任务只做关键路径冒烟，不追求全量覆盖；失败时保留 trace 便于定位。
  reporter: [
    ["list"],
    ["html", { outputFolder: "e2e-report", open: "never" }],
    ["json", { outputFile: "e2e-results.json" }],
  ],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  use: {
    baseURL: baseURL || "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    // 本地 Header 身份：只在 local + loopback 后端生效，生产环境会被拒绝。
    extraHTTPHeaders: userId ? { "X-User-Id": userId } : {},
    ...(storageState ? { storageState: storageState as never } : {}),
    locale: "zh-CN",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
