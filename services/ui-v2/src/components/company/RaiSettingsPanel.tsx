import { useCallback, useEffect, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  fetchRaiConfig,
  patchRaiConfig,
  probeRaiConnection,
  type RaiStatus,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.rai.title", defaultMessage: "Kết nối RAI MCP (Fail-safe)", description: "Tiêu đề cấu hình RAI MCP" },
  subtitle: { id: "shell.rai.subtitle", defaultMessage: "Cung cấp hướng dẫn cho b3_shape, b5_build, b6_verify. Nếu RAI lỗi hoặc JWT hết hạn, DAG vẫn tiếp tục an toàn.", description: "Mô tả ngắn RAI MCP" },
  noOrg: { id: "shell.rai.no-org", defaultMessage: "Chọn một dự án để xem trạng thái RAI MCP.", description: "Chưa có org" },
  enabledLabel: { id: "shell.rai.enabled", defaultMessage: "Bật lớp nối hướng dẫn RAI MCP", description: "Toggle bật RAI" },
  urlLabel: { id: "shell.rai.url", defaultMessage: "Địa chỉ máy chủ MCP", description: "Nhãn URL MCP" },
  timeoutLabel: { id: "shell.rai.timeout", defaultMessage: "Thời gian chờ tối đa (giây)", description: "Nhãn timeout" },
  policyLabel: { id: "shell.rai.policy", defaultMessage: "Chính sách khi RAI lỗi / hết hạn JWT", description: "Nhãn fallback policy" },
  policyContinue: { id: "shell.rai.policy.continue", defaultMessage: "Tiếp tục DAG không có RAI (khuyến nghị)", description: "Option continue" },
  policyEscalate: { id: "shell.rai.policy.escalate", defaultMessage: "Đánh dấu chờ người xem xét (không kẹt DAG)", description: "Option escalate" },
  tokenLabel: { id: "shell.rai.token-state", defaultMessage: "JWT Keycloak phía máy chủ", description: "Trạng thái biến môi trường JWT" },
  tokenSet: { id: "shell.rai.token-set", defaultMessage: "Đã cấu hình (ẩn bí mật)", description: "Đã có token" },
  tokenMissing: { id: "shell.rai.token-missing", defaultMessage: "Chưa cấu hình (AGENTOS_RAI_MCP_JWT)", description: "Chưa có token" },
  save: { id: "shell.rai.save", defaultMessage: "Lưu cấu hình", description: "Nút lưu cấu hình RAI" },
  saving: { id: "shell.rai.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  probe: { id: "shell.rai.probe", defaultMessage: "Kiểm tra kết nối", description: "Nút kiểm tra kết nối RAI" },
  probing: { id: "shell.rai.probing", defaultMessage: "Đang kiểm tra…", description: "Đang kiểm tra" },
  savedOk: { id: "shell.rai.saved", defaultMessage: "Đã lưu cấu hình RAI MCP.", description: "Thông báo đã lưu" },
  lastCheck: { id: "shell.rai.last-check", defaultMessage: "Kiểm tra gần nhất", description: "Nhãn thời điểm probe" },
  loadErr: { id: "shell.rai.load-err", defaultMessage: "Không tải được cấu hình RAI MCP", description: "Lỗi tải" },
  retry: { id: "shell.rai.retry", defaultMessage: "Thử lại", description: "Nút thử lại" },
});

function stateDot(status: string): string {
  if (status === "ok") return "bg-emerald-400";
  if (status === "auth_expired" || status === "upstream_error" || status === "unreachable") return "bg-rose-400";
  if (status === "timeout" || status === "not_configured") return "bg-amber-400";
  return "bg-slate-400";
}

export function RaiSettingsPanel({
  orgId,
  canEdit,
}: {
  orgId?: string;
  canEdit: boolean;
}) {
  const [data, setData] = useState<RaiStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [enabled, setEnabled] = useState(true);
  const [mcpUrl, setMcpUrl] = useState("https://rai.frt.vn/mcp");
  const [timeoutS, setTimeoutS] = useState(5);
  const [fallbackPolicy, setFallbackPolicy] = useState<"continue" | "escalate">("continue");
  const [saving, setSaving] = useState(false);
  const [probing, setProbing] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!orgId) return;
    setLoading(true);
    setError(null);
    try {
      const st = await fetchRaiConfig(orgId);
      setData(st);
      setEnabled(st.enabled);
      setMcpUrl(st.mcpUrl);
      setTimeoutS(st.timeoutS);
      setFallbackPolicy(st.fallbackPolicy);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.loadErr));
    } finally {
      setLoading(false);
    }
  }, [orgId]);

  useEffect(() => {
    void load();
  }, [load]);

  const onSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!orgId || !canEdit) return;
    setSaving(true);
    setFeedback(null);
    setError(null);
    try {
      const st = await patchRaiConfig({ orgId, enabled, mcpUrl, timeoutS, fallbackPolicy });
      setData(st);
      setFeedback(t(msgs.savedOk));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  const onProbe = async () => {
    if (!orgId) return;
    setProbing(true);
    setError(null);
    setFeedback(null);
    try {
      const st = await probeRaiConnection(orgId);
      setData(st);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setProbing(false);
    }
  };

  if (!orgId) {
    return (
      <section className="bbgo-card p-5 text-sm bbgo-muted">
        {t(msgs.noOrg)}
      </section>
    );
  }

  return (
    <section className="bbgo-card flex flex-col gap-5 p-5" data-testid="rai-settings-panel">
      <div>
        <h2 className="text-base font-semibold bbgo-text">{t(msgs.title)}</h2>
        <p className="mt-1 text-xs bbgo-muted">{t(msgs.subtitle)}</p>
      </div>

      {data && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3 text-xs">
          <div className="flex items-center gap-2">
            <span className={`h-2.5 w-2.5 rounded-full ${stateDot(data.status)}`} />
            <span className="font-medium bbgo-text">{data.statusLabel}</span>
            {data.lastDetail && <span className="bbgo-muted">— {data.lastDetail}</span>}
          </div>
          {data.lastCheckedAt && (
            <span className="font-mono text-[11px] bbgo-muted tabular-nums">
              {t(msgs.lastCheck)}: {new Date(data.lastCheckedAt).toLocaleString("vi-VN")}
            </span>
          )}
        </div>
      )}

      {loading && !data ? (
        <div className="h-32 animate-pulse rounded-lg bg-white/5" />
      ) : (
        <form onSubmit={onSave} className="flex flex-col gap-4 text-sm">
          <label className="flex items-center gap-2.5 bbgo-text">
            <input
              type="checkbox"
              checked={enabled}
              disabled={!canEdit}
              onChange={(e) => setEnabled(e.target.checked)}
              data-testid="rai-enabled-checkbox"
            />
            <span>{t(msgs.enabledLabel)}</span>
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-xs bbgo-muted">{t(msgs.urlLabel)}</span>
            <input
              type="url"
              required
              disabled={!canEdit}
              value={mcpUrl}
              onChange={(e) => setMcpUrl(e.target.value)}
              className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-xs bbgo-text disabled:opacity-60"
              data-testid="rai-url-input"
            />
          </label>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5">
              <span className="text-xs bbgo-muted">{t(msgs.timeoutLabel)}</span>
              <input
                type="number"
                min={1}
                max={30}
                step={0.5}
                disabled={!canEdit}
                value={timeoutS}
                onChange={(e) => setTimeoutS(Number(e.target.value))}
                className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-xs tabular-nums bbgo-text disabled:opacity-60"
                data-testid="rai-timeout-input"
              />
            </label>

            <label className="flex flex-col gap-1.5">
              <span className="text-xs bbgo-muted">{t(msgs.policyLabel)}</span>
              <select
                disabled={!canEdit}
                value={fallbackPolicy}
                onChange={(e) => setFallbackPolicy(e.target.value as "continue" | "escalate")}
                className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-xs bbgo-text disabled:opacity-60"
                data-testid="rai-policy-select"
              >
                <option value="continue">{t(msgs.policyContinue)}</option>
                <option value="escalate">{t(msgs.policyEscalate)}</option>
              </select>
            </label>
          </div>

          <div className="flex items-center justify-between border-t border-white/10 pt-3 text-xs">
            <span className="bbgo-muted">{t(msgs.tokenLabel)}</span>
            <span className={data?.tokenConfigured ? "text-emerald-300" : "text-amber-300"}>
              {data?.tokenConfigured ? t(msgs.tokenSet) : t(msgs.tokenMissing)}
            </span>
          </div>

          {error && (
            <div className="flex items-center gap-3 text-xs text-rose-300" role="alert">
              <span>{error}</span>
              <button type="button" className="bbgo-chip" onClick={() => void load()}>
                {t(msgs.retry)}
              </button>
            </div>
          )}
          {feedback && (
            <p className="text-xs text-emerald-300" role="status">{feedback}</p>
          )}

          <div className="flex flex-wrap items-center gap-2">
            {canEdit && (
              <button
                type="submit"
                disabled={saving}
                className="bbgo-chip is-active disabled:opacity-50"
                data-testid="rai-save-btn"
              >
                {saving ? t(msgs.saving) : t(msgs.save)}
              </button>
            )}
            <button
              type="button"
              disabled={probing}
              onClick={() => void onProbe()}
              className="bbgo-chip disabled:opacity-50"
              data-testid="rai-probe-btn"
            >
              {probing ? t(msgs.probing) : t(msgs.probe)}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
