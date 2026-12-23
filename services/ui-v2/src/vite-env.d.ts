/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
  readonly VITE_WS_BASE?: string;
  readonly VITE_JIRA_BROWSE_BASE?: string;
  /** Gốc API của trang chat nhúng (relay) — xem `lib/runtimeConfig.ts::getEmbedApiBase`. */
  readonly VITE_EMBED_API_BASE?: string;
  /** CHỈ khi `vite dev`: token thử cho trang nhúng chạy ngoài WebView (không bao giờ vào bản build). */
  readonly VITE_EMBED_DEV_TOKEN?: string;
}
interface ImportMeta {
  readonly env: ImportMetaEnv;
}
