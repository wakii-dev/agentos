/**
 * TaskPlan — the `work_plan` card (cowork-sheet-row-enrich R-2/R-10, §Design
 * "Thẻ Bản kế hoạch việc"): what Cowork understood the job to be, BEFORE it runs.
 *
 * One line per step with one label — "Em tự làm" / "Anh chị dạy em 1 lần" /
 * "Cần anh chị cho phép" — then a readiness footer that says, in plain words,
 * what is still missing; "Chạy" stays disabled until nothing is.
 *
 * The labels and the readiness come from the SERVER (derived deterministically
 * from the draft, R-2); this card only draws them. One local refinement: when the
 * host reports the person just granted the site a missing step needs
 * (`onSiteGrantDecided`), that item is ticked here at once — the server re-checks
 * every condition at confirm, so a stale tick can never start a run.
 *
 * "Chạy" is the existing confirm turn — `{kind:"confirm", of_turn, plan_hash,
 * decision:"approve"}` with the Idempotency-Key `chat.confirm` already derives —
 * so a double click cannot start two runs. `of_turn` is the plan's `plan_id`
 * (the turn the server stored the plan under).
 */
import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, FileSpreadsheet, Play } from "lucide-react";

import { Badge, Button, Card } from "@/components/ui";

import type { ConfirmCard, WorkPlanCard, WorkPlanStep } from "../cards";
import { isDesktopHost } from "../ipc";
import { onSiteGrantDecided } from "../ipcSiteGrant";
import { ConfirmAnswered } from "./ConfirmAnswered";
import { originHost } from "./PermissionRequestView";
import type { CoworkChat } from "./useCoworkChat";

const BADGE: Readonly<Record<WorkPlanStep["badge"], { text: string; cls: string }>> = {
  self: { text: "Em tự làm", cls: "bg-status-ok-bg text-status-ok" },
  teach: { text: "Anh chị dạy em 1 lần", cls: "bg-status-info-bg text-status-info" },
  permission: { text: "Cần anh chị cho phép", cls: "bg-status-warn-bg text-status-warn" },
};

const NUMBER = new Intl.NumberFormat("vi-VN");

/** The confirm turn "Chạy" sends — the same shape a `confirm` card's button sends. */
export function planConfirm(card: WorkPlanCard): ConfirmCard | null {
  if (!card.plan_hash) return null;
  return {
    card: "confirm",
    turn_id: card.plan_id,
    plan_hash: card.plan_hash,
    title: card.file.filename,
    effects: "read",
    delegation_level: "",
    rows: [],
    confirm_label: "Chạy",
    cancel_label: "Thôi",
  };
}

/** Readiness items still open, after the origins the host just reported granted. */
export function openItems(card: WorkPlanCard, granted: ReadonlySet<string>): WorkPlanCard["readiness"]["missing"] {
  const originOf = new Map(card.steps.map((s) => [s.step_key, s.origin] as const));
  return card.readiness.missing.filter((m) => {
    const origin = originOf.get(m.step_key);
    return !(origin && granted.has(origin));
  });
}

function FileLine({ file }: { file: WorkPlanCard["file"] }) {
  const hosts = file.hosts.map((h) => `${h.host} (${NUMBER.format(h.count)})`).join(", ");
  return (
    <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-muted" data-testid="work-plan-file">
      <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
      <span className="font-medium text-ink">{file.filename}</span>
      <span>· {NUMBER.format(file.rows)} dòng</span>
      {file.link_column && <span>· cột link “{file.link_column}”</span>}
      {hosts && <span>· {hosts}</span>}
    </p>
  );
}

export function WorkPlanView({ card, chat }: { card: WorkPlanCard; chat: CoworkChat }) {
  const [granted, setGranted] = useState<ReadonlySet<string>>(() => new Set());
  const desktop = isDesktopHost();
  const wanted = useMemo(() => new Set(card.steps.flatMap((s) => (s.origin ? [s.origin] : []))), [card.steps]);

  useEffect(() => {
    if (!desktop || wanted.size === 0) return undefined;
    let unlisten: (() => void) | null = null;
    let gone = false;
    void onSiteGrantDecided((event) => {
      if (!event.granted || !wanted.has(event.origin)) return;
      setGranted((all) => new Set([...all, event.origin]));
    })
      .then((stop) => (gone ? stop() : (unlisten = stop)))
      // No host listener ⇒ no local tick; the server's readiness still stands.
      .catch(() => undefined);
    return () => {
      gone = true;
      unlisten?.();
    };
  }, [desktop, wanted]);

  const open = openItems(card, granted);
  // Fail-closed: "not ok" with nothing listed stays not ready — only ticking off
  // every listed item (or the server's own ok) opens "Chạy".
  const ready = card.readiness.ok || (card.readiness.missing.length > 0 && open.length === 0);
  const confirm = planConfirm(card);
  const decision = chat.decisions[card.plan_id];
  return (
    <Card className="p-4">
      <section data-testid="card-work_plan" data-card="work_plan" data-plan-id={card.plan_id}
        data-ready={ready ? "true" : "false"} aria-label="Bản kế hoạch việc" className="flex flex-col gap-3">
        <div className="flex flex-col gap-1">
          <h3 className="text-base font-semibold text-ink">Bản kế hoạch việc</h3>
          <FileLine file={card.file} />
        </div>
        <ol className="flex flex-col divide-y divide-line-soft rounded-xl border border-line" aria-label="Các bước">
          {card.steps.map((step, i) => {
            const done = step.origin !== undefined && granted.has(step.origin);
            return (
              <li key={step.step_key} data-step-key={step.step_key} data-badge={step.badge}
                className="flex flex-wrap items-start gap-x-3 gap-y-1 px-3 py-2">
                <span className="mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full bg-card-2 text-xs font-semibold text-muted" aria-hidden="true">
                  {i + 1}
                </span>
                <span className="min-w-0 flex-1 text-sm text-ink">{step.text}</span>
                <span className="flex flex-wrap items-center gap-1.5">
                  <Badge className={BADGE[step.badge].cls}>{BADGE[step.badge].text}</Badge>
                  {step.origin && (
                    <span className="text-xs text-muted" data-testid={`work-plan-origin-${step.step_key}`}>
                      {done ? "✓ đã cho phép" : "đọc"} {originHost(step.origin)}
                    </span>
                  )}
                </span>
              </li>
            );
          })}
        </ol>
        <div className="flex flex-wrap items-center justify-between gap-2" data-testid="work-plan-readiness">
          {ready ? (
            <p className="flex items-center gap-1.5 text-sm text-status-ok" role="status">
              <CheckCircle2 className="h-4 w-4" aria-hidden="true" />Đã sẵn sàng chạy.
            </p>
          ) : (
            <p className="text-sm text-ink" role="status">
              Còn {open.length} việc trước khi chạy: {open.map((m) => m.text).join("; ")}.
            </p>
          )}
          {decision ? <ConfirmAnswered decision={decision} /> : (
            <Button data-testid="work-plan-run" disabled={!ready || !confirm || chat.busy}
              onClick={() => confirm && chat.confirm(confirm, "approve")}>
              <Play className="h-4 w-4" aria-hidden="true" />Chạy
            </Button>
          )}
        </div>
        {!confirm && <p className="text-xs text-muted">Kế hoạch này chưa chạy được ngay — anh chị nói thêm với em trong khung chat nhé.</p>}
        <details className="text-xs text-muted">
          <summary className="cursor-pointer select-none rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-accent">Chi tiết</summary>
          <ul className="mt-1 flex flex-col gap-0.5">
            {card.steps.map((step) => (
              <li key={step.step_key}>
                {step.step_key}: mức {step.permission_level}{step.origin ? ` · ${step.origin}` : ""}{step.reader ? ` · cách đọc ${step.reader}` : ""}
              </li>
            ))}
            {card.file.sheet && <li>Trang tính: {card.file.sheet}</li>}
          </ul>
        </details>
      </section>
    </Card>
  );
}
