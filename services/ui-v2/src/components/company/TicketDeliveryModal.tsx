import { useEffect, useState, type FormEvent } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { sanitizeSafeHttpUrl } from "@/lib/diffReview";
import type { TicketCheckStatus, TicketDeliveryInfo, TicketPrState } from "@/lib/session";

const msgs = defineMessages({
  title: { id: "shell.board.delivery.modal-title", defaultMessage: "Cập nhật PR/MR & CI/CD — {id}", description: "Tiêu đề modal cập nhật PR và CI trên ticket" },
  branch: { id: "shell.board.delivery.branch", defaultMessage: "Nhánh Git (Branch)", description: "Nhãn nhập nhánh git" },
  branchPh: { id: "shell.board.delivery.branch-ph", defaultMessage: "feat/ten-tinh-nang", description: "Placeholder nhánh git" },
  prNumber: { id: "shell.board.delivery.pr-number", defaultMessage: "Số PR / MR", description: "Nhãn số PR/MR" },
  prState: { id: "shell.board.delivery.pr-state", defaultMessage: "Trạng thái PR / MR", description: "Nhãn trạng thái PR/MR" },
  prStateNone: { id: "shell.board.delivery.pr-none", defaultMessage: "Chưa gắn PR", description: "Chưa gắn PR" },
  prStateDraft: { id: "shell.board.delivery.pr-draft", defaultMessage: "Bản nháp (Draft)", description: "PR draft" },
  prStateOpen: { id: "shell.board.delivery.pr-open", defaultMessage: "Đang mở (Open)", description: "PR open" },
  prStateMerged: { id: "shell.board.delivery.pr-merged", defaultMessage: "Đã gộp (Merged)", description: "PR merged" },
  prStateClosed: { id: "shell.board.delivery.pr-closed", defaultMessage: "Đã đóng (Closed)", description: "PR closed" },
  prUrl: { id: "shell.board.delivery.pr-url", defaultMessage: "Đường dẫn PR / MR", description: "Nhãn đường dẫn PR" },
  prUrlPh: { id: "shell.board.delivery.pr-url-ph", defaultMessage: "https://github.com/org/repo/pull/142", description: "Placeholder URL PR" },
  buildStatus: { id: "shell.board.delivery.build-status", defaultMessage: "Trạng thái Build", description: "Nhãn trạng thái Build" },
  testStatus: { id: "shell.board.delivery.test-status", defaultMessage: "Trạng thái Test", description: "Nhãn trạng thái Test" },
  checkUnknown: { id: "shell.board.delivery.check-unknown", defaultMessage: "Chưa rõ", description: "Trạng thái CI chưa rõ" },
  checkPending: { id: "shell.board.delivery.check-pending", defaultMessage: "Đang chạy", description: "Trạng thái CI đang chạy" },
  checkPassing: { id: "shell.board.delivery.check-passing", defaultMessage: "Đạt", description: "Trạng thái CI đạt" },
  checkFailing: { id: "shell.board.delivery.check-failing", defaultMessage: "Lỗi", description: "Trạng thái CI lỗi" },
  testsPassed: { id: "shell.board.delivery.tests-passed", defaultMessage: "Test đạt", description: "Số lượng test đạt" },
  testsTotal: { id: "shell.board.delivery.tests-total", defaultMessage: "Tổng số test", description: "Tổng số test" },
  ciUrl: { id: "shell.board.delivery.ci-url", defaultMessage: "Đường dẫn CI/CD log", description: "Nhãn URL CI log" },
  ciUrlPh: { id: "shell.board.delivery.ci-url-ph", defaultMessage: "https://github.com/org/repo/actions/runs/…", description: "Placeholder URL CI" },
  summary: { id: "shell.board.delivery.summary", defaultMessage: "Tóm tắt ngắn (tuỳ chọn)", description: "Nhãn tóm tắt lỗi hoặc kết quả" },
  summaryPh: { id: "shell.board.delivery.summary-ph", defaultMessage: "Vd: 2 test tích hợp auth bị timeout…", description: "Placeholder tóm tắt" },
  cancel: { id: "shell.board.delivery.cancel", defaultMessage: "Huỷ", description: "Nút huỷ" },
  save: { id: "shell.board.delivery.save", defaultMessage: "Lưu cập nhật", description: "Nút lưu thông tin PR/CI" },
  saving: { id: "shell.board.delivery.saving", defaultMessage: "Đang lưu…", description: "Đang lưu" },
  errPrUrl: { id: "shell.board.delivery.err-pr-url", defaultMessage: "Đường dẫn PR/MR phải bắt đầu bằng http:// hoặc https://", description: "Lỗi URL PR không hợp lệ" },
  errCiUrl: { id: "shell.board.delivery.err-ci-url", defaultMessage: "Đường dẫn CI/CD phải bắt đầu bằng http:// hoặc https://", description: "Lỗi URL CI không hợp lệ" },
  errTests: { id: "shell.board.delivery.err-tests", defaultMessage: "Số test đạt không được lớn hơn tổng số test.", description: "Lỗi số test không hợp lệ" },
});

export interface TicketDeliveryModalProps {
  open: boolean;
  ticketId: string;
  initial?: TicketDeliveryInfo | null;
  onClose: () => void;
  onSave: (patch: Partial<TicketDeliveryInfo>) => Promise<void>;
}

export function TicketDeliveryModal({
  open,
  ticketId,
  initial,
  onClose,
  onSave,
}: TicketDeliveryModalProps) {
  const [branch, setBranch] = useState("");
  const [prNumber, setPrNumber] = useState("");
  const [prState, setPrState] = useState<TicketPrState | "">("");
  const [prUrl, setPrUrl] = useState("");
  const [buildStatus, setBuildStatus] = useState<TicketCheckStatus>("unknown");
  const [testStatus, setTestStatus] = useState<TicketCheckStatus>("unknown");
  const [testsPassed, setTestsPassed] = useState("");
  const [testsTotal, setTestsTotal] = useState("");
  const [ciUrl, setCiUrl] = useState("");
  const [summary, setSummary] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setBranch(initial?.branch ?? "");
    setPrNumber(initial?.prNumber ? String(initial.prNumber) : "");
    setPrState(initial?.prState ?? "");
    setPrUrl(initial?.prUrl ?? "");
    setBuildStatus(initial?.buildStatus ?? "unknown");
    setTestStatus(initial?.testStatus ?? "unknown");
    setTestsPassed(
      initial?.testsPassed !== null && initial?.testsPassed !== undefined
        ? String(initial.testsPassed)
        : "",
    );
    setTestsTotal(
      initial?.testsTotal !== null && initial?.testsTotal !== undefined
        ? String(initial.testsTotal)
        : "",
    );
    setCiUrl(initial?.ciUrl ?? "");
    setSummary(initial?.summary ?? "");
    setError("");
  }, [open, initial]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    const trimmedPrUrl = prUrl.trim();
    if (trimmedPrUrl && !sanitizeSafeHttpUrl(trimmedPrUrl)) {
      setError(t(msgs.errPrUrl));
      return;
    }
    const trimmedCiUrl = ciUrl.trim();
    if (trimmedCiUrl && !sanitizeSafeHttpUrl(trimmedCiUrl)) {
      setError(t(msgs.errCiUrl));
      return;
    }
    const passedNum = testsPassed.trim() === "" ? null : Math.max(0, Math.floor(Number(testsPassed)));
    const totalNum = testsTotal.trim() === "" ? null : Math.max(0, Math.floor(Number(testsTotal)));
    if (passedNum !== null && totalNum !== null && passedNum > totalNum) {
      setError(t(msgs.errTests));
      return;
    }
    const prNum = prNumber.trim() === "" ? null : Math.max(1, Math.floor(Number(prNumber)));

    setBusy(true);
    try {
      await onSave({
        branch: branch.trim() || null,
        prNumber: Number.isFinite(prNum ?? NaN) ? prNum : null,
        prState: prState === "" ? null : prState,
        prUrl: trimmedPrUrl || null,
        buildStatus,
        testStatus,
        testsPassed: passedNum !== null && Number.isFinite(passedNum) ? passedNum : null,
        testsTotal: totalNum !== null && Number.isFinite(totalNum) ? totalNum : null,
        ciUrl: trimmedCiUrl || null,
        summary: summary.trim() || null,
      });
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4 backdrop-blur-sm"
      onClick={onClose}
      data-testid="ticket-delivery-modal"
    >
      <form
        onSubmit={(e) => void handleSubmit(e)}
        onClick={(e) => e.stopPropagation()}
        className="flex w-[min(96vw,540px)] flex-col gap-3.5 rounded-xl border border-white/12 bg-[#0d1424] p-5 text-white shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-white/[0.08] pb-3">
          <h2 className="text-sm font-semibold text-white">
            {t(msgs.title, { id: ticketId })}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t(msgs.cancel)}
            className="rounded px-2 py-1 text-xs text-white/60 hover:bg-white/[0.08] hover:text-white"
          >
            {"×"}
          </button>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.branch)}</span>
            <input
              type="text"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder={t(msgs.branchPh)}
              className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 font-mono text-xs text-white outline-none focus:border-hud-cyan/60"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.prNumber)}</span>
            <input
              type="number"
              min={1}
              value={prNumber}
              onChange={(e) => setPrNumber(e.target.value)}
              data-testid="delivery-pr-number"
              className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 font-mono text-xs tabular-nums text-white outline-none focus:border-hud-cyan/60"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.prState)}</span>
            <select
              value={prState}
              onChange={(e) => setPrState(e.target.value as TicketPrState | "")}
              data-testid="delivery-pr-state"
              className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 text-xs text-white outline-none focus:border-hud-cyan/60"
            >
              <option value="">{t(msgs.prStateNone)}</option>
              <option value="draft">{t(msgs.prStateDraft)}</option>
              <option value="open">{t(msgs.prStateOpen)}</option>
              <option value="merged">{t(msgs.prStateMerged)}</option>
              <option value="closed">{t(msgs.prStateClosed)}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.prUrl)}</span>
            <input
              type="url"
              value={prUrl}
              onChange={(e) => setPrUrl(e.target.value)}
              placeholder={t(msgs.prUrlPh)}
              className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 text-xs text-white outline-none focus:border-hud-cyan/60"
            />
          </label>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.buildStatus)}</span>
            <select
              value={buildStatus}
              onChange={(e) => setBuildStatus(e.target.value as TicketCheckStatus)}
              data-testid="delivery-build-status"
              className="rounded-lg border border-white/12 bg-[#060a14] px-2 py-1.5 text-xs text-white outline-none focus:border-hud-cyan/60"
            >
              <option value="unknown">{t(msgs.checkUnknown)}</option>
              <option value="pending">{t(msgs.checkPending)}</option>
              <option value="passing">{t(msgs.checkPassing)}</option>
              <option value="failing">{t(msgs.checkFailing)}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.testStatus)}</span>
            <select
              value={testStatus}
              onChange={(e) => setTestStatus(e.target.value as TicketCheckStatus)}
              data-testid="delivery-test-status"
              className="rounded-lg border border-white/12 bg-[#060a14] px-2 py-1.5 text-xs text-white outline-none focus:border-hud-cyan/60"
            >
              <option value="unknown">{t(msgs.checkUnknown)}</option>
              <option value="pending">{t(msgs.checkPending)}</option>
              <option value="passing">{t(msgs.checkPassing)}</option>
              <option value="failing">{t(msgs.checkFailing)}</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.testsPassed)}</span>
            <input
              type="number"
              min={0}
              value={testsPassed}
              onChange={(e) => setTestsPassed(e.target.value)}
              data-testid="delivery-tests-passed"
              className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 font-mono text-xs tabular-nums text-white outline-none focus:border-hud-cyan/60"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-white/75">
            <span>{t(msgs.testsTotal)}</span>
            <input
              type="number"
              min={0}
              value={testsTotal}
              onChange={(e) => setTestsTotal(e.target.value)}
              data-testid="delivery-tests-total"
              className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 font-mono text-xs tabular-nums text-white outline-none focus:border-hud-cyan/60"
            />
          </label>
        </div>

        <label className="flex flex-col gap-1 text-xs text-white/75">
          <span>{t(msgs.ciUrl)}</span>
          <input
            type="url"
            value={ciUrl}
            onChange={(e) => setCiUrl(e.target.value)}
            placeholder={t(msgs.ciUrlPh)}
            className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 text-xs text-white outline-none focus:border-hud-cyan/60"
          />
        </label>

        <label className="flex flex-col gap-1 text-xs text-white/75">
          <span>{t(msgs.summary)}</span>
          <input
            type="text"
            maxLength={300}
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
            placeholder={t(msgs.summaryPh)}
            className="rounded-lg border border-white/12 bg-[#060a14] px-2.5 py-1.5 text-xs text-white outline-none focus:border-hud-cyan/60"
          />
        </label>

        {error && (
          <p className="text-xs text-hud-red" role="alert">
            {error}
          </p>
        )}

        <div className="flex items-center justify-end gap-2 border-t border-white/[0.08] pt-3">
          <button
            type="button"
            onClick={onClose}
            className="whitespace-nowrap rounded-lg border border-white/12 px-3 py-1.5 text-xs text-white/75 hover:bg-white/[0.06]"
          >
            {t(msgs.cancel)}
          </button>
          <button
            type="submit"
            disabled={busy}
            data-testid="delivery-save-btn"
            className="whitespace-nowrap rounded-lg bg-hud-cyan px-4 py-1.5 text-xs font-semibold text-hud-bg hover:opacity-90 disabled:opacity-50"
          >
            {busy ? t(msgs.saving) : t(msgs.save)}
          </button>
        </div>
      </form>
    </div>
  );
}
