/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
  /** 置 "1" 时关闭运行时配置拉取（本地 E2E 栈使用，见 services/apiBase.ts）。 */
  readonly VITE_DISABLE_RUNTIME_CONFIG?: string;
  readonly VITE_PROJECT_ID?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
