/* eslint-disable formatjs/no-literal-string-in-jsx */
import { useCallback, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  addOrcaEnvironment,
  createOrcaPairingOffer,
  fetchOrcaEnvironments,
  removeOrcaEnvironment,
  type OrcaEnvironment,
  type OrcaPairingOffer,
} from "@/lib/session";

type PairHostPanelProps = {
  autoFocus?: boolean;
  onChanged?: () => void;
};

export function PairHostPanel({ autoFocus = false, onChanged }: PairHostPanelProps) {
  const queryClient = useQueryClient();
  const [environments, setEnvironments] = useState<OrcaEnvironment[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [name, setName] = useState("");
  const [pairingCode, setPairingCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [removingKey, setRemovingKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [offerAddress, setOfferAddress] = useState("");
  const [offerLoading, setOfferLoading] = useState(false);
  const [offerError, setOfferError] = useState<string | null>(null);
  const [offer, setOffer] = useState<OrcaPairingOffer | null>(null);
  const [copiedOffer, setCopiedOffer] = useState(false);

  const loadEnvironments = useCallback(async () => {
    setLoadingList(true);
    try {
      const list = await fetchOrcaEnvironments();
      setEnvironments(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không tải được danh sách host đã pair");
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadEnvironments();
  }, [loadEnvironments]);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setSuccess(null);

    const trimmedName = name.trim();
    const trimmedCode = pairingCode.trim();
    if (!trimmedName || !trimmedCode) {
      setError("Vui lòng nhập đầy đủ tên host và pairing code.");
      return;
    }
    if (trimmedName.toLowerCase() === "local") {
      setError("Tên 'local' được hệ thống giữ riêng — vui lòng chọn tên khác.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await addOrcaEnvironment({ name: trimmedName, pairingCode: trimmedCode });
      setEnvironments(res.environments ?? []);
      setName("");
      setPairingCode("");
      const savedName = res.environment?.name || trimmedName;
      setSuccess(
        res.updatedExisting
          ? `Đã cập nhật kết nối tới host "${savedName}".`
          : `Đã pair thành công host "${savedName}".`
      );
      void queryClient.invalidateQueries({ queryKey: ["company-snapshot"] });
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pair host thất bại");
    } finally {
      setSubmitting(false);
    }
  }

  async function onRemove(env: OrcaEnvironment) {
    const selector = env.id || env.name;
    if (!selector) return;
    setError(null);
    setSuccess(null);
    setRemovingKey(selector);
    try {
      const res = await removeOrcaEnvironment(selector);
      setEnvironments(res.environments ?? []);
      setSuccess(`Đã gỡ host "${env.name}".`);
      void queryClient.invalidateQueries({ queryKey: ["company-snapshot"] });
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể gỡ host pair");
    } finally {
      setRemovingKey(null);
    }
  }

  async function onGenerateOffer(rotate = false) {
    setOfferError(null);
    setCopiedOffer(false);
    setOfferLoading(true);
    try {
      const res = await createOrcaPairingOffer({
        address: offerAddress.trim() || undefined,
        rotate,
      });
      setOffer(res);
      if (!res.available) {
        setOfferError(res.guidance || res.reason || "Máy này chưa mở địa chỉ pair công khai.");
      }
    } catch (err) {
      setOfferError(err instanceof Error ? err.message : "Không thể tạo pairing code");
    } finally {
      setOfferLoading(false);
    }
  }

  async function onCopyOffer() {
    if (!offer?.pairingUrl) return;
    try {
      await navigator.clipboard.writeText(offer.pairingUrl);
      setCopiedOffer(true);
      window.setTimeout(() => setCopiedOffer(false), 2000);
    } catch {
      setOfferError("Không copy được tự động — hãy chọn đoạn mã và sao chép thủ công.");
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(320px,420px)_1fr]">
        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text">Add Pair (Kết nối máy Orca)</h2>
          </div>
          <p className="bbgo-muted mb-4 text-xs leading-relaxed">
            Dán mã pairing code từ máy chạy Orca khác (<code className="text-hud-amber">orca pair</code>) để
            đồng bộ bot, repo và chat trực tiếp trên portal.
          </p>

          <form onSubmit={onSubmit} className="flex flex-col gap-3">
            <label className="flex flex-col gap-1">
              <span className="bbgo-muted text-xs">Tên host (dùng nội bộ, không dùng &quot;local&quot;)</span>
              <input
                type="text"
                required
                autoFocus={autoFocus}
                placeholder="vd: mac-studio, vps-prod"
                value={name}
                onChange={(e) => setName(e.target.value)}
                data-testid="pair-host-name-input"
                className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text outline-none focus:border-hud-amber/50"
              />
            </label>

            <label className="flex flex-col gap-1">
              <span className="bbgo-muted text-xs">Pairing code</span>
              <input
                type="text"
                required
                placeholder="orca://pair?code=..."
                value={pairingCode}
                onChange={(e) => setPairingCode(e.target.value)}
                data-testid="pair-code-input"
                className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-xs bbgo-text outline-none focus:border-hud-amber/50"
              />
            </label>

            <div className="flex items-center gap-2 pt-1">
              <button
                type="submit"
                disabled={submitting}
                data-testid="add-pair-submit"
                className="bbgo-chip bbgo-chip-orca cursor-pointer disabled:opacity-50"
              >
                {submitting ? "Đang pair..." : "+ Add Pair"}
              </button>
            </div>

            {error && (
              <div
                role="alert"
                data-testid="pair-error"
                className="rounded-lg border border-status-err/30 bg-status-err-bg px-3 py-2 text-xs text-status-err"
              >
                {error}
              </div>
            )}
            {success && (
              <div
                role="status"
                data-testid="pair-success"
                className="rounded-lg border border-status-ok/30 bg-status-ok-bg px-3 py-2 text-xs text-status-ok"
              >
                {success}
              </div>
            )}
          </form>
        </section>

        <section className="bbgo-card p-5">
          <div className="bbgo-card-head">
            <h2 className="bbgo-text">Hosts đã pair</h2>
            <div className="flex items-center gap-2">
              <span className="bbgo-count-chip" data-testid="paired-hosts-count">
                {environments.length}
              </span>
              <button
                type="button"
                onClick={() => void loadEnvironments()}
                disabled={loadingList}
                className="bbgo-chip text-xs"
              >
                {loadingList ? "Đang tải..." : "Làm mới"}
              </button>
            </div>
          </div>

          {environments.length === 0 ? (
            <div className="bbgo-muted rounded-lg border border-dashed border-white/10 px-4 py-6 text-center text-xs">
              {loadingList
                ? "Đang kiểm tra các host đã pair..."
                : "Chưa có host từ xa nào được pair. Nhập tên host và pairing code ở khung bên cạnh để thêm."}
            </div>
          ) : (
            <ul className="flex flex-col gap-2 text-sm">
              {environments.map((env) => {
                const key = env.id || env.name;
                const isRemoving = removingKey === key;
                return (
                  <li
                    key={key}
                    className="bbgo-item-row min-w-0 justify-between gap-3"
                    data-testid={`paired-host-${env.name}`}
                  >
                    <span className="bbgo-avatar">{env.name.slice(0, 1).toUpperCase()}</span>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="bbgo-text truncate font-medium">{env.name}</span>
                        {env.hostPlatform && (
                          <span className="bbgo-chip px-1.5 py-0.5 text-[10px]">{env.hostPlatform}</span>
                        )}
                      </div>
                      <div className="bbgo-muted truncate font-mono text-[11px]">
                        {env.endpoint ? `${env.endpoint} • ` : ""}
                        id: {env.id}
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={isRemoving}
                      onClick={() => void onRemove(env)}
                      data-testid={`remove-pair-${env.name}`}
                      className="bbgo-chip shrink-0 border-status-err/30 text-xs text-status-err hover:bg-status-err-bg disabled:opacity-50"
                    >
                      {isRemoving ? "Đang gỡ..." : "Gỡ pair"}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>

      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h2 className="bbgo-text">Tạo Pairing Code của máy này</h2>
        </div>
        <p className="bbgo-muted mb-3 text-xs leading-relaxed">
          Tạo mã <code className="text-hud-amber">orca://pair?code=...</code> để máy Orca khác kết nối vào runtime hiện tại.
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            placeholder="Địa chỉ host/IP hoặc tunnel (tùy chọn, vd: 100.64.1.20:6768)"
            value={offerAddress}
            onChange={(e) => setOfferAddress(e.target.value)}
            data-testid="pair-offer-address-input"
            className="min-w-[240px] flex-1 rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-xs bbgo-text outline-none focus:border-hud-amber/50"
          />
          <button
            type="button"
            disabled={offerLoading}
            onClick={() => void onGenerateOffer(false)}
            data-testid="generate-pair-code-btn"
            className="bbgo-chip bbgo-chip-orca text-xs disabled:opacity-50"
          >
            {offerLoading ? "Đang tạo..." : "Lấy Pairing Code"}
          </button>
          <button
            type="button"
            disabled={offerLoading}
            onClick={() => void onGenerateOffer(true)}
            data-testid="rotate-pair-code-btn"
            className="bbgo-chip text-xs disabled:opacity-50"
          >
            Đổi mã mới
          </button>
        </div>

        {offerError && (
          <div
            role="alert"
            data-testid="pair-offer-error"
            className="mt-3 rounded-lg border border-status-err/30 bg-status-err-bg px-3 py-2 text-xs text-status-err"
          >
            {offerError}
          </div>
        )}

        {offer?.available && offer.pairingUrl && (
          <div className="mt-3 flex flex-col gap-2 rounded-lg border border-white/10 bg-white/5 p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="bbgo-muted text-xs">
                Endpoint: <span className="bbgo-text font-mono">{offer.endpoint || "auto"}</span>
              </span>
              <button
                type="button"
                onClick={() => void onCopyOffer()}
                data-testid="copy-pair-code-btn"
                className="bbgo-chip text-xs"
              >
                {copiedOffer ? "Đã copy!" : "Copy mã"}
              </button>
            </div>
            <input
              type="text"
              readOnly
              value={offer.pairingUrl}
              onFocus={(e) => e.currentTarget.select()}
              data-testid="pair-offer-url"
              className="w-full rounded border border-white/10 bg-hud-bg px-2.5 py-1.5 font-mono text-[11px] bbgo-text outline-none"
            />
          </div>
        )}
      </section>
    </div>
  );
}
