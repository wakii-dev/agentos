/**
 * Typed client cho các thao tác **đăng nhập trên máy** của một lượt chạy (spec
 * teach-recorded-workflow-e2e R-8 · R-13 · R-16 · R-20; hợp đồng
 * `contracts/openapi/agentos-core.yaml` §devices):
 *   • `POST /devices/probes` — "Kiểm phiên ngay" cho các bước máy của một quy trình
 *     (mỗi (máy, origin, hồ sơ) một dòng `dsp_…`).
 *   • `POST /devices/probes/{probe_id}/open-login` — mở trang đăng nhập trên máy, ĐÚNG
 *     hồ sơ (mặc định ⇒ cửa sổ Chrome thường; cách ly ⇒ hồ sơ của dòng đó). Người tự gõ.
 *   • `POST /devices/jobs/{job_id}/retry` — "Tôi đã đăng nhập": đưa job đang chờ về
 *     hàng đợi (route có sẵn, DE O-4); không bước nào đã xong bị chạy lại.
 * Chỉ chủ máy làm được (người khác ⇒ 404, không lộ id). Mọi request qua `lib/http.ts`.
 */
import { call } from "@/lib/http";

export interface DeviceSessionProbe {
  probe_id: string;
  device_id: string;
  origin: string;
  profile_mode: "default" | "isolated";
  profile_key?: string | null;
  row_label?: string | null;
  step_id?: string | null;
  workflow_id?: string | null;
  result: "pending" | "ok" | "login_required" | "offline" | "error";
  created_at: string;
  finished_at?: string | null;
  notified_at?: string | null;
  firing_at?: string | null;
  job_id?: string | null;
}

export interface DeviceOpenLoginAck {
  probe_id: string;
  job_id: string;
}

const enc = encodeURIComponent;

export const deviceProbesApi = {
  create(body: { workflow_id: string; step_id?: string | null }): Promise<{ items: DeviceSessionProbe[] }> {
    return call(`/devices/probes`, { method: "POST", body });
  },
  openLogin(probeId: string): Promise<DeviceOpenLoginAck> {
    return call(`/devices/probes/${enc(probeId)}/open-login`, { method: "POST" });
  },
  retryJob(jobId: string): Promise<Record<string, unknown>> {
    return call(`/devices/jobs/${enc(jobId)}/retry`, { method: "POST" });
  },
};

/** Probe khớp một ô chờ đăng nhập: cùng origin + cùng hồ sơ (mặc định ⇔ không khoá). */
export function probeForWait(
  probes: DeviceSessionProbe[], wait: { origin: string; profile_mode: string; profile_key?: string | null },
): DeviceSessionProbe | undefined {
  return probes.find((p) => p.origin === wait.origin && p.profile_mode === wait.profile_mode
    && (p.profile_key ?? null) === (wait.profile_key ?? null) && p.result !== "offline");
}
