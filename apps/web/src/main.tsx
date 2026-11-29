import React from "react";
import ReactDOM from "react-dom/client";

import App from "./App";
import { bootstrapApiBase } from "./services/apiBase";

const root = document.getElementById("root");
if (!root) {
  throw new Error("找不到 #root 挂载点");
}

/**
 * 先解析后端地址再渲染：运行时配置可能覆盖构建期地址（后端换域名时
 * 无需重建前端）。解析失败不阻塞——退回构建期地址或缓存值。
 */
async function start() {
  await bootstrapApiBase();
  ReactDOM.createRoot(root!).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
}

void start();
