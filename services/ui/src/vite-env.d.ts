/// <reference types="vite/client" />

interface ImportMetaEnv {
  // Telemetry — see services/ui/src/lib/telemetry.ts (S13 E9 / ADR-0004)
  readonly VITE_TELEMETRY_ENABLED?: string;
  readonly VITE_OTLP_ENDPOINT?: string;
  readonly VITE_SERVICE_NAME?: string;
  readonly VITE_SERVICE_VERSION?: string;
  readonly VITE_TENANT_ID?: string;
  readonly VITE_DEPLOYMENT_ENV?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
