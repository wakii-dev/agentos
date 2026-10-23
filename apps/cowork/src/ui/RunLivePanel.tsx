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

import { type MapView, itemLabel, mapItemStatusLabel } from "../runLive";
import { phaseLabel } from "../runStatus";
import { ProfileReset } from "./ProfileReset";
import { RunResultView } from "./RunResultView";
import { useRunLive } from "./useRunLive";

const ITEM_TONE: Record<string, string> = {
  ok: "text-status-ok",
  failed: "text-status-err",
  account_mismatch: "text-status-err",
  awaiting_login: "text-status-warn",
  running: "text-status-info",
  pending: "text-muted",
};

function MapSteps({ stepId, map }: { stepId: string; map: MapView }) {
  const indexes = Array.from({ length: map.total }, (_, i) => i);
  return (
    <div data-testid={`run-map-${stepId}`}>
      <p className="text-xs font-semibold text-ink">{stepId} · {map.total} lượt</p>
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

export function RunLivePanel({ runId, onClose }: { runId: string; onClose: () => void }) {
  const { state, card, error, resume } = useRunLive(runId);
  const maps = Object.entries(state.maps);
  return (
    <div className="flex flex-col gap-3" data-testid="run-live" data-run-id={runId} data-phase={state.phase ?? ""}>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-ink">Lượt chạy {runId}</h3>
          <Button variant="ghost" className="px-3 py-1 text-xs" data-testid="run-live-close" onClick={onClose}>Đóng</Button>
        </div>
        <p className="mt-1 text-xs text-muted" role="status" data-testid="run-live-phase">
          {state.phase ? phaseLabel(state.phase) : "Đang kết nối…"}
        </p>
        {maps.length > 0 && (
          <div className="mt-2 flex flex-col gap-2">
            {maps.map(([stepId, map]) => <MapSteps key={stepId} stepId={stepId} map={map} />)}
          </div>
        )}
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

      {card && <RunResultView card={card} />}
      {error && <ErrorNote message={error} />}
    </div>
  );
}
