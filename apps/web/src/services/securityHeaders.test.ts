/**
 * 静态托管安全头与反爬文件的**存在性 + 关键指令**校验。
 *
 * 为什么用单测守：`public/_headers`、`public/robots.txt`、`public/_redirects`
 * 是纯文本配置，没有任何类型系统能发现"有人删了一行"。它们一旦缺失，
 * 线上就会出现点击劫持、被搜索引擎收录、深链接 404——而本地开发完全正常。
 */

import { describe, expect, it } from "vitest";

/**
 * 用 Vite 的 `?raw` 导入读取静态文件。
 *
 * 为什么不用 `node:fs`：本项目 tsconfig 只声明 `vite/client` 类型
 * （刻意不引入 `@types/node`，避免前端代码误用 Node API）。`?raw`
 * 是 Vite 的一等能力，测试与构建走同一条解析路径。
 */
import headersFile from "../../public/_headers?raw";
import redirectsFile from "../../public/_redirects?raw";
import robotsFile from "../../public/robots.txt?raw";

const FILES: Record<string, string> = {
  "_headers": headersFile,
  "_redirects": redirectsFile,
  "robots.txt": robotsFile,
};

function read(name: string): string {
  const content = FILES[name];
  if (content === undefined) {
    throw new Error(`未知静态文件：${name}`);
  }
  return content;
}

describe("Cloudflare Pages 安全配置", () => {
  it("_headers 声明了点击劫持 / 嗅探 / 引用泄漏 / 权限四类基线", () => {
    const headers = read("_headers");
    expect(headers).toContain("X-Frame-Options: DENY");
    expect(headers).toContain("X-Content-Type-Options: nosniff");
    expect(headers).toContain("Referrer-Policy:");
    expect(headers).toContain("Permissions-Policy:");
  });

  it("CSP 不含 unsafe-eval，且 frame-ancestors 为 none", () => {
    const csp = read("_headers")
      .split("\n")
      .find((line) => line.startsWith("  Content-Security-Policy:"));
    expect(csp).toBeTruthy();
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("object-src 'none'");
    expect(csp).not.toContain("unsafe-eval");
  });

  it("带哈希的静态资源长期缓存", () => {
    expect(read("_headers")).toContain("immutable");
  });

  it("robots.txt 禁止一切爬虫索引（反爬基线）", () => {
    const robots = read("robots.txt");
    expect(robots).toContain("User-agent: *");
    expect(robots).toContain("Disallow: /");
  });

  it("SPA 回退把深链接交给 index.html", () => {
    const redirects = read("_redirects");
    expect(redirects).toContain("/*  /index.html  200");
  });
});
