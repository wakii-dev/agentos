/**
 * Thẻ của Cổng ý định trên Tím Portal (spec tax-reconciliation-onboarding R-1).
 *
 * Presentational + một mutation: dữ liệu thẻ do server dựng và kiểm theo union
 * `chat_card` (cùng hợp đồng với Cowork), FE chỉ vẽ. Thẻ lạ bị bỏ qua — chữ của
 * lượt (`done.reply`) vẫn hiện, lượt không vỡ.
 *
 * - `confirm`    → "Đồng ý"/"Thôi" gọi `POST /kb/chat/confirm` (cửa `plan_hash` chung).
 * - `run_status` → trạng thái + link `/runs/:id`.
 * - `next_steps` → link trong Portal (mở phiên Dạy việc, danh sách lượt chạy…).
 * - `clarify`    → các lựa chọn; bấm ⇒ hỏi lại đúng câu đó kèm `intent_label`.
 * - `held`       → không vẽ thêm: câu giữ lại đã là chữ của lượt (`done.reply`).
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { ExternalLink, PlayCircle } from "lucide-react";
import { kbApi } from "@/lib/kbApi";
import { INTENT_CARD, runPhaseCls } from "@/lib/kbLabels";
import type {
  KbChatCard, KbConfirmCard, KbConfirmResult, KbIntentClarifyCard, KbNextStepsCard,
  KbRunStatusCard,
} from "@/lib/kbTypes";
import { Badge, Button } from "@/components/ui";

export interface IntentCardsProps {
  cards: KbChatCard[] | null | undefined;
  /** Người dùng chọn một lựa chọn trên thẻ hỏi lại. */
  onPickIntent?: (label: string) => void;
  disabled?: boolean;
}

/** Khoá chống trùng theo THẺ: bấm lại cùng thẻ ⇒ server trả đúng lượt đã chạy. */
export function confirmIdempotencyKey(card: KbConfirmCard): string {
  return `kb-${card.turn_id}-${card.plan_hash.replace(/^sha256:/, "").slice(0, 24)}`;
}

export function RunStatusView({ card }: { card: KbRunStatusCard }) {
  const steps = INTENT_CARD.steps(card.step_index, card.steps_total);
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl bg-card-2 px-3 py-2 text-sm text-ink"
      data-card="run_status">
      <Badge className={runPhaseCls(card.phase)}>{card.status_text}</Badge>
      {steps && <span className="text-xs text-muted">{steps}</span>}
      {card.degraded_reason && <span className="text-xs text-muted">{card.degraded_reason}</span>}
      <Link to={`/runs/${encodeURIComponent(card.run_id)}`}
        className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline">
        {INTENT_CARD.openRun} <ExternalLink className="h-3 w-3" aria-hidden="true" />
      </Link>
    </div>
  );
}

function ConfirmView({ card, disabled }: { card: KbConfirmCard; disabled?: boolean }) {
  const [result, setResult] = useState<KbConfirmResult | null>(null);
  const confirm = useMutation({
    mutationFn: (decision: "approve" | "cancel") =>
      kbApi.confirmPlan({ turn_id: card.turn_id, plan_hash: card.plan_hash, decision },
        confirmIdempotencyKey(card)),
    onSuccess: setResult,
  });
  if (result?.cancelled) return <p className="text-sm text-muted">{INTENT_CARD.cancelled}</p>;
  if (result?.card) {
    return (
      <div className="flex flex-col gap-2">
        {result.reply
          ? <p className="whitespace-pre-line text-sm text-ink" data-confirm-reply>{result.reply}</p>
          : <p className="text-sm text-ink">{INTENT_CARD.started}</p>}
        <RunStatusView card={result.card} />
      </div>
    );
  }
  const busy = confirm.isPending || !!disabled;
  return (
    <div className="rounded-xl border border-line bg-card-2 p-3" data-card="confirm">
      <p className="text-sm font-semibold text-ink">{card.title}</p>
      {card.rows.length > 0 && (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          {card.rows.map((row) => (
            <div key={row.label} className="contents">
              <dt className="text-muted">{row.label}</dt>
              <dd className="text-ink">{row.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <div className="mt-3 flex gap-2">
        <Button type="button" disabled={busy} onClick={() => confirm.mutate("approve")}
          aria-label={`${card.confirm_label}: ${card.title}`}>
          <PlayCircle className="h-4 w-4" aria-hidden="true" />
          {confirm.isPending ? INTENT_CARD.confirming : card.confirm_label}
        </Button>
        <Button type="button" variant="ghost" disabled={busy} onClick={() => confirm.mutate("cancel")}>
          {card.cancel_label}
        </Button>
      </div>
      {confirm.isError && (
        <p role="alert" className="mt-2 text-xs text-status-err">{INTENT_CARD.confirmFailed}</p>
      )}
    </div>
  );
}

/**
 * Đường dẫn trong Portal mà một `link` được phép trỏ tới: `/seg/seg…`, segment mờ,
 * không scheme, không `//host`, không query — cùng luật Cowork (`cards.ts::isPortalPath`).
 * `Link to="//host"` của react-router là link NGOÀI, nên `startsWith("/")` không đủ.
 */
export function isPortalPath(path: string): boolean {
  // A segment may carry a DOT between word runs: an HO-shared workflow instance id is
  // `<id>.<tenant>` (`pack_v2.instance_id`). Without it the "Mở «…» để nhập thông tin" link
  // to such a workflow was silently dropped (E2E-4). `.`/`..` and leading/trailing dots
  // stay refused.
  return path.length <= 512
    && /^(\/[A-Za-z0-9_-]{1,128}(\.[A-Za-z0-9_-]{1,128})*){1,8}$/.test(path);
}

function NextStepsView({ card }: { card: KbNextStepsCard }) {
  const links = card.options.filter((o) => o.kind === "link" && isPortalPath(o.id));
  if (!links.length) return null;
  return (
    <div className="flex flex-wrap gap-2" data-card="next_steps">
      {links.map((o) => (
        <Link key={o.id} to={o.id}
          className="inline-flex items-center gap-1 rounded-full border border-line bg-card px-3 py-1.5 text-xs font-semibold text-ink hover:border-accent/35">
          {o.label} <ExternalLink className="h-3 w-3" aria-hidden="true" />
        </Link>
      ))}
    </div>
  );
}

function ClarifyView({ card, onPick, disabled }: {
  card: KbIntentClarifyCard; onPick?: (label: string) => void; disabled?: boolean;
}) {
  if (!onPick || !card.options.length) return null;
  return (
    <div className="flex flex-col items-start gap-2" role="group" aria-label={INTENT_CARD.clarifyGroup}
      data-card="clarify">
      {card.options.map((o) => (
        <Button key={o.label} type="button" variant="ghost" disabled={disabled}
          className="justify-start text-left" onClick={() => onPick(o.label)}>
          {o.title}
        </Button>
      ))}
    </div>
  );
}

export function IntentCards({ cards, onPickIntent, disabled }: IntentCardsProps) {
  if (!cards?.length) return null;
  return (
    <div className="mt-3 flex flex-col gap-2">
      {cards.map((card, index) => {
        const key = `${card.card}-${index}`;
        switch (card.card) {
          case "confirm":
            return <ConfirmView key={key} card={card} disabled={disabled} />;
          case "run_status":
            return <RunStatusView key={key} card={card} />;
          case "next_steps":
            return <NextStepsView key={key} card={card} />;
          case "clarify":
            return <ClarifyView key={key} card={card} onPick={onPickIntent} disabled={disabled} />;
          case "held":
            return null; // the same copy is already the turn's text (`done.reply`)
          default:
            return null;
        }
      })}
    </div>
  );
}
