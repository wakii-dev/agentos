import { useState } from "react";
import { defineMessages, t, useLocale } from "@/lib/i18n";
import { seedOnboardingSample } from "@/lib/session";

const msgs = defineMessages({
  title: {
    id: "shell.onboarding.title",
    defaultMessage: "Thiết lập nhanh AgentOS",
    description: "Tiêu đề hộp thoại Onboarding Wizard",
  },
  subtitle: {
    id: "shell.onboarding.subtitle",
    defaultMessage: "Kiểm tra kết nối Orca và khởi tạo dữ liệu làm việc chỉ trong một bước.",
    description: "Phụ đề hộp thoại Onboarding Wizard",
  },
  stepRuntimeTitle: {
    id: "shell.onboarding.runtime-title",
    defaultMessage: "1. Kết nối Orca Runtime",
    description: "Bước 1 kiểm tra kết nối Orca",
  },
  runtimeOrca: {
    id: "shell.onboarding.runtime-orca",
    defaultMessage: "Orca cục bộ đang kết nối · Sẵn sàng điều phối digital worker cục bộ.",
    description: "Trạng thái Orca đang bật",
  },
  runtimeOffline: {
    id: "shell.onboarding.runtime-offline",
    defaultMessage: "Orca cục bộ chưa kết nối. Hãy khởi động hoặc ghép nối Orca daemon trong Cài đặt.",
    description: "Trạng thái Orca ngoại tuyến",
  },
  stepSampleTitle: {
    id: "shell.onboarding.sample-title",
    defaultMessage: "2. Khởi tạo Workspace mẫu",
    description: "Bước 2 nạp dữ liệu mẫu",
  },
  sampleDesc: {
    id: "shell.onboarding.sample-desc",
    defaultMessage: "Tạo sẵn 2 ticket mẫu, DAG task và 1 Gate chờ duyệt để trải nghiệm ngay Ticket Board và Desk OS.",
    description: "Mô tả nạp workspace mẫu",
  },
  sampleCta: {
    id: "shell.onboarding.sample-cta",
    defaultMessage: "Nạp Workspace mẫu",
    description: "Nút nạp dữ liệu mẫu",
  },
  sampleBusy: {
    id: "shell.onboarding.sample-busy",
    defaultMessage: "Đang khởi tạo…",
    description: "Nút đang nạp dữ liệu mẫu",
  },
  sampleDone: {
    id: "shell.onboarding.sample-done",
    defaultMessage: "Đã sẵn sàng ({tickets} ticket, {gates} gate đang chờ).",
    description: "Thông báo sau khi nạp workspace mẫu",
  },
  stepStartTitle: {
    id: "shell.onboarding.start-title",
    defaultMessage: "3. Bắt đầu ngay",
    description: "Bước 3 chọn màn hình bắt đầu",
  },
  goTickets: {
    id: "shell.onboarding.go-tickets",
    defaultMessage: "Mở Ticket Board",
    description: "Nút mở Ticket Board",
  },
  goDesk: {
    id: "shell.onboarding.go-desk",
    defaultMessage: "Vào Bàn làm việc",
    description: "Nút vào Bàn làm việc",
  },
  close: {
    id: "shell.onboarding.close",
    defaultMessage: "Đóng",
    description: "Nút đóng wizard",
  },
});

export function OnboardingWizardModal({
  open,
  onClose,
  onWorkspaceSeeded,
  orcaConnected = false,
  onOpenTickets,
  onOpenDesk,
}: {
  open: boolean;
  onClose: () => void;
  onWorkspaceSeeded?: () => void;
  orcaConnected?: boolean;
  onOpenTickets?: () => void;
  onOpenDesk?: () => void;
}) {
  useLocale();
  const [seeding, setSeeding] = useState(false);
  const [seedInfo, setSeedInfo] = useState<{ ticketsCount: number; gatesCount: number } | null>(null);
  const [seedErr, setSeedErr] = useState<string | null>(null);

  if (!open) return null;

  const markDone = () => {
    try {
      window.localStorage.setItem("agentos.onboarding.done.v1", "1");
    } catch {
      /* ignore */
    }
  };

  const handleClose = () => {
    markDone();
    onClose();
  };

  const handleSeed = async () => {
    setSeeding(true);
    setSeedErr(null);
    try {
      const res = await seedOnboardingSample();
      setSeedInfo({ ticketsCount: res.ticketsCount, gatesCount: res.gatesCount });
      markDone();
      onWorkspaceSeeded?.();
    } catch (err) {
      setSeedErr(err instanceof Error ? err.message : String(err));
    } finally {
      setSeeding(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
      onClick={handleClose}
      data-testid="onboarding-wizard-modal"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg space-y-4 rounded-2xl border border-white/12 bg-[#0b1222] p-6 text-slate-100 shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-white">{t(msgs.title)}</h2>
            <p className="mt-1 text-xs text-slate-400">{t(msgs.subtitle)}</p>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label={t(msgs.close)}
            className="rounded-lg px-2 py-1 text-sm text-slate-400 hover:bg-white/10 hover:text-white"
          >
            {"×"}
          </button>
        </div>

        <div className="space-y-3">
          <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3.5">
            <div className="text-xs font-semibold text-slate-200">{t(msgs.stepRuntimeTitle)}</div>
            <p className="mt-1 text-xs leading-relaxed text-slate-300" data-testid="onboarding-orca-status">
              {orcaConnected ? t(msgs.runtimeOrca) : t(msgs.runtimeOffline)}
            </p>
          </div>

          <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0 flex-1">
                <div className="text-xs font-semibold text-slate-200">{t(msgs.stepSampleTitle)}</div>
                <p className="mt-1 text-xs leading-relaxed text-slate-400">{t(msgs.sampleDesc)}</p>
              </div>
              <button
                type="button"
                disabled={seeding}
                onClick={() => void handleSeed()}
                data-testid="onboarding-seed-btn"
                className="shrink-0 whitespace-nowrap rounded-lg border border-sky-400/45 bg-sky-500/20 px-3 py-1.5 text-xs font-semibold text-sky-100 transition-colors hover:bg-sky-500/30 disabled:opacity-50"
              >
                {seeding ? t(msgs.sampleBusy) : t(msgs.sampleCta)}
              </button>
            </div>
            {seedInfo && (
              <p className="mt-2 text-xs text-emerald-300" data-testid="onboarding-seed-done">
                {t(msgs.sampleDone, { tickets: seedInfo.ticketsCount, gates: seedInfo.gatesCount })}
              </p>
            )}
            {seedErr && (
              <p className="mt-2 text-xs text-rose-300" role="alert">
                {seedErr}
              </p>
            )}
          </div>

          <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3.5">
            <div className="text-xs font-semibold text-slate-200">{t(msgs.stepStartTitle)}</div>
            <div className="mt-2.5 flex flex-wrap items-center gap-2">
              {onOpenTickets && (
                <button
                  type="button"
                  onClick={() => {
                    markDone();
                    onClose();
                    onOpenTickets();
                  }}
                  data-testid="onboarding-go-tickets"
                  className="whitespace-nowrap rounded-lg border border-cyan-400/45 bg-cyan-500/20 px-3 py-1.5 text-xs font-semibold text-cyan-100 transition-colors hover:bg-cyan-500/30"
                >
                  {t(msgs.goTickets)}
                </button>
              )}
              {onOpenDesk && (
                <button
                  type="button"
                  onClick={() => {
                    markDone();
                    onClose();
                    onOpenDesk();
                  }}
                  data-testid="onboarding-go-desk"
                  className="whitespace-nowrap rounded-lg border border-white/12 bg-white/[0.05] px-3 py-1.5 text-xs font-medium text-slate-100 transition-colors hover:bg-white/10"
                >
                  {t(msgs.goDesk)}
                </button>
              )}
            </div>
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="button"
            onClick={handleClose}
            className="rounded-lg px-3 py-1.5 text-xs font-medium text-slate-400 hover:bg-white/8 hover:text-white"
          >
            {t(msgs.close)}
          </button>
        </div>
      </div>
    </div>
  );
}
