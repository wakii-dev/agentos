/**
 * "Lượt chạy" — one shift watched live, the same state the Portal shows (spec
 * teach-recorded-workflow-e2e R-16, D-3 "Cowork · Lượt chạy"): the phase, each
 * map step's items i/N with their row labels, one sign-in box per waiting row
 * ("Đăng nhập cho: <dòng>") and the result card when the shift ends.
 *
 * No password field anywhere: the person signs in on the site, in the Chrome
 * window the host opened for that row's profile (R-8), then says so here.
 */
import { KeyRound } from "lucide-react";

import { Badge, Button, Card, ErrorNote } from "@/components/ui";

import { type MapView, itemLabel, mapItemStatusLabel, mapProgress, remainingLabel } from "../runLive";
import { phaseLabel } from "../runStatus";
import { ProfileReset } from "./ProfileReset";
import { ErrorRecoveryView } from "./ErrorRecoveryView";
import type { RunResultCard } from "../cards";
import { DownloadableRunResult, drawnWhole } from "./RunResultView";
import type { CoworkChat } from "./useCoworkChat";
import { useRunLive } from "./useRunLive";

const ITEM_TONE: Record<string, string> = {
  ok: "text-status-ok",
  failed: "text-status-err",
  account_mismatch: "text-status-err",
  awaiting_login: "text-status-warn",
  running: "text-status-info",
  pending: "text-muted",
};

/**
 * TaskProgress (cowork-sheet-row-enrich, 10 trạng thái UI "Executing"): one
 * plain sentence above the per-row list — which row, how many, roughly how long.
 */
export function MapProgressLine({ map }: { map: MapView }) {
  const p = mapProgress(map);
  let text: string;
  if (p.current === null) {
    text = `Đã xong ${p.done}/${p.total} dòng` + (p.failed > 0 ? ` · ${p.failed} dòng chưa làm được` : "");
  } else {
    text = `Đang xử lý dòng ${p.current}/${p.total}`;
    if (p.remainingSeconds !== null) text += ` · ${remainingLabel(p.remainingSeconds)}`;
    if (p.failed > 0) text += ` · ${p.failed} dòng chưa làm được`;
  }
  return (
    <div className="flex flex-col gap-1" data-testid="run-map-progress" data-done={p.done} data-total={p.total}>
      <p className="text-sm text-ink" role="status" aria-live="polite">{text}</p>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-card-2" role="progressbar"
        aria-label="Tiến độ các dòng" aria-valuemin={0} aria-valuemax={p.total} aria-valuenow={p.done}>
        <div className="h-full rounded-full bg-accent" style={{ width: `${p.total ? (100 * p.done) / p.total : 0}%` }} />
      </div>
    </div>
  );
}

function MapSteps({ stepId, ordinal, map }: { stepId: string; ordinal: number; map: MapView }) {
  const indexes = Array.from({ length: map.total }, (_, i) => i);
  return (
    <div data-testid={`run-map-${stepId}`}>
      <MapProgressLine map={map} />
      <p className="mt-2 text-xs font-semibold text-ink">Bước {ordinal} · {map.total} lượt</p>
      <ul className="mt-1 flex flex-col gap-0.5 text-xs">
        {indexes.map((i) => {
          const item = map.items[i];
          return (
            <li key={i} data-index={i} data-status={item?.status ?? "pending"} className={ITEM_TONE[item?.status ?? "pending"]}>
              [{i + 1}/{map.total}] {itemLabel(i, item)} — {mapItemStatusLabel(item?.status ?? "pending")}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** The open conversation draws this run's whole result, in the wider place: once is enough. */
export function chatShowsResult(chat: CoworkChat, runId: string): boolean {
  const cards = chat.turns.flatMap((turn) => (turn.role === "assistant" ? turn.cards : []));
  const shown = cards.find((c): c is RunResultCard => c.card === "run_result" && c.run_id === runId)
    ?? chat.late[runId]?.result;
  return shown !== undefined && shown !== null && drawnWhole(shown) && !shown.diff?.length;
}

export function RunLivePanel({ runId, onClose, chat }: {
  runId: string;
  onClose: () => void;
  /** The chat the recovery chips go back through (same as the in-chat card); absent ⇒ no recovery card. */
  chat?: CoworkChat;
}) {
  const { state, card, recovery, error, doing, failure, refused, resume } = useRunLive(runId);
  const maps = Object.entries(state.maps);
  const inChat = chat !== undefined && chatShowsResult(chat, runId);
  return (
    <div className="flex flex-col gap-3" data-testid="run-live" data-run-id={runId} data-phase={state.phase ?? ""}>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-ink">Lượt chạy</h3>
          <Button variant="ghost" className="px-3 py-1 text-xs" data-testid="run-live-close" onClick={onClose}>Đóng</Button>
        </div>
        <p className="mt-1 text-xs text-muted" role="status" data-testid="run-live-phase">
          {state.phase ? phaseLabel(state.phase) : refused ? "Không xem được diễn biến" : "Đang kết nối…"}
        </p>
        {doing && <p className="mt-1 text-sm text-ink" data-testid="run-live-step">{doing}</p>}
        {failure && <p role="alert" className="mt-1 text-sm text-status-err" data-testid="run-live-failure">{failure}</p>}
        {maps.length > 0 && (
          <div className="mt-2 flex flex-col gap-2">
            {maps.map(([stepId, map], i) => <MapSteps key={stepId} stepId={stepId} ordinal={i + 1} map={map} />)}
          </div>
        )}
        {/* R-4: ids only here, never on the main surface. */}
        <details className="mt-2 text-xs text-muted" data-testid="run-live-details">
          <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Chi tiết</summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            <li>Mã lượt chạy: {runId}</li>
            {maps.map(([stepId], i) => <li key={stepId}>Bước {i + 1}: {stepId}</li>)}
          </ul>
        </details>
      </Card>

      {state.logins.map((wait) => (
        <div key={`${wait.step_id}:${wait.row_label ?? ""}`} role="alert" data-testid="run-login"
          data-step-id={wait.step_id} data-profile={wait.profile_mode}
          className="flex flex-col gap-2 rounded-xl bg-status-warn-bg px-4 py-3">
          <p className="flex items-center gap-2 text-sm font-semibold text-status-warn">
            <KeyRound className="h-4 w-4 shrink-0" aria-hidden="true" />
            Đăng nhập cho: {wait.row_label ?? wait.origin}
          </p>
          <p className="text-xs text-ink">
            {wait.profile_mode === "isolated"
              ? "Đã mở trang đăng nhập trong hồ sơ riêng của dòng này (cửa sổ Chrome riêng)."
              : "Đã mở trang đăng nhập trong Chrome anh chị vẫn dùng."}{" "}
            Gõ tài khoản và mã xác nhận trên trang đó, rồi bấm nút dưới đây.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button className="px-3 py-1 text-xs" data-testid="run-login-resume"
              disabled={!wait.job_id || wait.resumeSent} onClick={() => resume(wait)}>
              Tôi đã đăng nhập
            </Button>
            {wait.resumeSent && <Badge className="bg-card text-muted">Đã báo — đang chạy tiếp…</Badge>}
            {!wait.job_id && <span className="text-xs text-muted">Bước này chưa có việc trên máy để chạy tiếp.</span>}
            {wait.profile_mode === "isolated" && wait.profile_key && <ProfileReset profileKey={wait.profile_key} />}
          </div>
        </div>
      ))}

      {/* R-3: the one place the full cell-by-cell result is drawn (the chat shows the summary). */}
      {card && (inChat
        ? <p className="px-1 text-sm text-muted" data-testid="run-live-in-chat">Kết quả nằm trong hội thoại.</p>
        : <DownloadableRunResult card={card} />)}
      {recovery && chat && <ErrorRecoveryView card={recovery} chat={chat} />}
      {error && <ErrorNote message={error} />}
    </div>
  );
}
