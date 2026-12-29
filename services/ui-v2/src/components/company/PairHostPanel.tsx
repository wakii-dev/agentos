import { useCallback, useEffect, useRef, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import {
  addOrcaEnvironment,
  createOrcaPairingOffer,
  fetchOrcaEnvironments,
  removeOrcaEnvironment,
  type OrcaEnvironment,
  type OrcaPairingOffer,
} from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.pair.title", defaultMessage: "Ghép nối máy Orca (Pair Host)", description: "Tiêu đề màn Pair Host" },
  subtitle: { id: "shell.pair.subtitle", defaultMessage: "Kết nối máy chủ Orca từ xa bằng pairing code hoặc tạo mã mời cho máy khác ghép vào.", description: "Mô tả ngắn Pair Host" },
  addTitle: { id: "shell.pair.add-title", defaultMessage: "Kết nối máy Orca từ xa", description: "Tiêu đề form thêm host" },
  nameLabel: { id: "shell.pair.name-label", defaultMessage: "Tên máy (host alias)", description: "Nhãn tên máy" },
  namePh: { id: "shell.pair.name-ph", defaultMessage: "Ví dụ: mac-studio-hn", description: "Placeholder tên máy" },
  codeLabel: { id: "shell.pair.code-label", defaultMessage: "Mã ghép nối (pairing code)", description: "Nhãn pairing code" },
  codePh: { id: "shell.pair.code-ph", defaultMessage: "Dán pairing code hoặc orca://pair/…", description: "Placeholder pairing code" },
  submit: { id: "shell.pair.submit", defaultMessage: "Ghép nối ngay", description: "Nút ghép nối host" },
  submitting: { id: "shell.pair.submitting", defaultMessage: "Đang ghép nối…", description: "Nút đang ghép nối" },
  pairedOk: { id: "shell.pair.paired-ok", defaultMessage: "Đã ghép nối host \"{name}\" thành công.", description: "Thông báo ghép nối thành công" },
  listTitle: { id: "shell.pair.list-title", defaultMessage: "Danh sách máy đã ghép nối", description: "Tiêu đề danh sách environment" },
  empty: { id: "shell.pair.empty", defaultMessage: "Chưa có máy Orca từ xa nào được ghép nối.", description: "Danh sách host rỗng" },
  remove: { id: "shell.pair.remove", defaultMessage: "Gỡ kết nối", description: "Nút gỡ environment" },
  removing: { id: "shell.pair.removing", defaultMessage: "Đang gỡ…", description: "Đang gỡ environment" },
  offerTitle: { id: "shell.pair.offer-title", defaultMessage: "Chia sẻ mã ghép nối của máy này", description: "Tiêu đề tạo pairing offer" },
  offerCreate: { id: "shell.pair.offer-create", defaultMessage: "Tạo pairing code", description: "Nút tạo pairing offer" },
  offerRotate: { id: "shell.pair.offer-rotate", defaultMessage: "Xoay mã mới", description: "Nút xoay pairing code" },
  offerCreating: { id: "shell.pair.offer-creating", defaultMessage: "Đang tạo mã…", description: "Đang tạo pairing offer" },
  offerUnavailable: { id: "shell.pair.offer-unavailable", defaultMessage: "Chưa thể tạo pairing offer.", description: "Không khả dụng" },
  copy: { id: "shell.pair.copy", defaultMessage: "Sao chép", description: "Nút copy pairing URL" },
  copied: { id: "shell.pair.copied", defaultMessage: "Đã chép!", description: "Đã sao chép pairing URL" },
  loadErr: { id: "shell.pair.load-err", defaultMessage: "Không tải được danh sách host đã ghép nối", description: "Lỗi tải danh sách" },
  offline: { id: "shell.pair.offline", defaultMessage: "Mất kết nối", description: "Trạng thái host Orca từ xa đang offline" },
});

export function PairHostPanel({ autoFocus = false }: { autoFocus?: boolean }) {
  const [envs, setEnvs] = useState<OrcaEnvironment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [pairingCode, setPairingCode] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [removingId, setRemovingId] = useState<string | null>(null);

  const [offer, setOffer] = useState<OrcaPairingOffer | null>(null);
  const [offerBusy, setOfferBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  const nameInputRef = useRef<HTMLInputElement>(null);

  const loadEnvs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await fetchOrcaEnvironments();
      setEnvs(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.loadErr));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadEnvs();
  }, [loadEnvs]);

  useEffect(() => {
    if (autoFocus) {
      nameInputRef.current?.focus();
    }
  }, [autoFocus]);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || !pairingCode.trim()) return;
    setSubmitting(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await addOrcaEnvironment({
        name: name.trim(),
        pairingCode: pairingCode.trim(),
      });
      setEnvs(res.environments ?? []);
      setFeedback(t(msgs.pairedOk, { name: res.environment?.name ?? name.trim() }));
      setName("");
      setPairingCode("");
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.loadErr));
    } finally {
      setSubmitting(false);
    }
  }

  async function onRemove(env: OrcaEnvironment) {
    const selector = env.id || env.name;
    setRemovingId(selector);
    setError(null);
    try {
      const res = await removeOrcaEnvironment(selector);
      setEnvs(res.environments ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.loadErr));
    } finally {
      setRemovingId(null);
    }
  }

  async function onCreateOffer(rotate = false) {
    setOfferBusy(true);
    setError(null);
    setCopied(false);
    try {
      const res = await createOrcaPairingOffer({ rotate });
      setOffer(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : t(msgs.offerUnavailable));
    } finally {
      setOfferBusy(false);
    }
  }

  async function onCopyOffer(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      /* clipboard blocked */
    }
  }

  return (
    <div className="flex flex-col gap-5" data-testid="pair-host-panel">
      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h2 className="bbgo-text font-semibold">{t(msgs.title)}</h2>
          <span className="bbgo-count-chip">{envs.length}</span>
        </div>
        <p className="mt-1 text-xs bbgo-muted">{t(msgs.subtitle)}</p>

        <form onSubmit={onSubmit} className="mt-4 flex flex-col gap-3">
          <h3 className="text-xs font-semibold uppercase tracking-wide bbgo-muted">{t(msgs.addTitle)}</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1 text-xs">
              <span className="bbgo-muted">{t(msgs.nameLabel)}</span>
              <input
                ref={nameInputRef}
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t(msgs.namePh)}
                className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm bbgo-text outline-none"
                data-testid="pair-host-name-input"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs">
              <span className="bbgo-muted">{t(msgs.codeLabel)}</span>
              <input
                type="text"
                required
                value={pairingCode}
                onChange={(e) => setPairingCode(e.target.value)}
                placeholder={t(msgs.codePh)}
                className="rounded-lg border border-white/10 bg-white/5 px-3 py-2 font-mono text-sm bbgo-text outline-none"
                data-testid="pair-host-code-input"
              />
            </label>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="submit"
              disabled={submitting || !name.trim() || !pairingCode.trim()}
              className="bbgo-chip is-accent cursor-pointer disabled:opacity-50"
              data-testid="pair-host-submit"
            >
              {submitting ? t(msgs.submitting) : t(msgs.submit)}
            </button>
            {feedback && <span className="text-xs text-emerald-400">{feedback}</span>}
            {error && <span role="alert" className="text-xs text-rose-400">{error}</span>}
          </div>
        </form>
      </section>

      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text font-semibold">{t(msgs.listTitle)}</h3>
          <span className="bbgo-count-chip">{envs.length}</span>
        </div>
        {loading ? (
          <div className="py-4 text-xs bbgo-muted">…</div>
        ) : envs.length === 0 ? (
          <p className="py-4 text-xs bbgo-muted" data-testid="pair-host-empty">{t(msgs.empty)}</p>
        ) : (
          <ul className="mt-3 divide-y divide-white/8">
            {envs.map((env) => {
              const selector = env.id || env.name;
              return (
                <li
                  key={selector}
                  className="flex items-center justify-between gap-3 py-2.5"
                  data-testid={`pair-env-${selector}`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span
                        className={`h-2 w-2 shrink-0 rounded-full ${
                          env.online === true
                            ? "bg-emerald-400"
                            : env.online === false
                              ? "bg-rose-400"
                              : "bg-slate-400"
                        }`}
                        aria-hidden="true"
                      />
                      <span className="truncate text-sm font-semibold bbgo-text">{env.name}</span>
                      {env.hostPlatform && (
                        <span className="bbgo-chip text-[10px]">{env.hostPlatform}</span>
                      )}
                      {env.online === false && (
                        <span className="font-mono text-[10px] text-rose-300">{t(msgs.offline)}</span>
                      )}
                    </div>
                    {env.endpoint && (
                      <p className="mt-0.5 truncate font-mono text-xs bbgo-muted">{env.endpoint}</p>
                    )}
                    {env.online === false && env.error && (
                      <p className="mt-0.5 text-[11px] text-rose-300/90" data-testid={`pair-env-error-${selector}`}>
                        {env.error}
                      </p>
                    )}
                  </div>
                  <button
                    type="button"
                    disabled={removingId === selector}
                    onClick={() => void onRemove(env)}
                    className="bbgo-task-mini-btn text-rose-300 hover:bg-rose-500/20"
                    data-testid={`pair-env-remove-${selector}`}
                  >
                    {removingId === selector ? t(msgs.removing) : t(msgs.remove)}
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className="bbgo-card p-5">
        <div className="bbgo-card-head">
          <h3 className="bbgo-text font-semibold">{t(msgs.offerTitle)}</h3>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={offerBusy}
            onClick={() => void onCreateOffer(false)}
            className="bbgo-chip cursor-pointer"
            data-testid="pair-offer-create"
          >
            {offerBusy ? t(msgs.offerCreating) : t(msgs.offerCreate)}
          </button>
          {offer?.available && (
            <button
              type="button"
              disabled={offerBusy}
              onClick={() => void onCreateOffer(true)}
              className="bbgo-chip cursor-pointer"
              data-testid="pair-offer-rotate"
            >
              {t(msgs.offerRotate)}
            </button>
          )}
        </div>
        {offer && (
          <div className="mt-3 rounded-lg border border-white/10 bg-white/5 p-3 text-xs">
            {offer.available && offer.pairingUrl ? (
              <div className="flex items-center justify-between gap-2">
                <code className="min-w-0 flex-1 truncate font-mono text-cyan-300">
                  {offer.pairingUrl}
                </code>
                <button
                  type="button"
                  onClick={() => void onCopyOffer(offer.pairingUrl!)}
                  className="bbgo-task-mini-btn shrink-0"
                  data-testid="pair-offer-copy"
                >
                  {copied ? t(msgs.copied) : t(msgs.copy)}
                </button>
              </div>
            ) : (
              <p className="bbgo-muted">{offer.guidance || offer.reason || t(msgs.offerUnavailable)}</p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
