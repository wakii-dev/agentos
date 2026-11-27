/**
 * Thẻ của Cổng ý định trên Tím Portal (spec tax-reconciliation-onboarding R-1).
 *
 * Presentational + một mutation: dữ liệu thẻ do server dựng và kiểm theo union
 * `chat_card` (cùng hợp đồng với Cowork), FE chỉ vẽ. Thẻ lạ bị bỏ qua — chữ của
 * lượt (`done.reply`) vẫn hiện, lượt không vỡ.
 *
 * - `confirm`    → "Sửa" (khi thẻ có `edit_form`) mở form điền sẵn ⇒ `onSubmitForm`; "Đồng ý"/"Thôi" ⇒ `onConfirm`: hook gọi `POST /kb/chat/confirm` với
 *                  `follow: true` và theo dõi lượt chạy NGAY trong hội thoại (R-8/R-12).
 * - `run_status` → trạng thái + link `/runs/:id`.
 * - `approval`   → phiếu duyệt lượt chạy đang chờ (tin về lượt chạy, R-8); người có quyền
 *   mở hộp quyết định ngay trong chat (`ChatApprovalCard`, spec chat-inline-approval).
 * - `next_steps` → link trong Portal (mở phiên Dạy việc, danh sách lượt chạy…), và chip
 *                  `recheck:<run_id>` "Em đăng nhập rồi, kiểm lại" ⇒ `onRecheck` (R-8).
 * - `clarify`    → các lựa chọn; bấm ⇒ hỏi lại đúng câu đó kèm `intent_label`.
 * - `run_result` → bảng kết quả khai ở `result_steps` ngay trong tin (`ChatRunResults`,
 *                  spec chat-run-result-tables R-4); không có `results` ⇒ không vẽ gì.
 * - `held`       → không vẽ thêm: câu giữ lại đã là chữ của lượt (`done.reply`).
 * - `form`       → ô còn thiếu ngay trong chat (access-request-chat-self-service R-1);
 *                  gửi ⇒ lượt chat kế qua `onSubmitForm`.
 * - Chờ kết nối cá nhân (R-17): `run_status` ở `awaiting_login`, hoặc link `next_steps`
 *   tới "Kết nối của tôi" ⇒ thẻ hướng dẫn 3 bước.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, Pencil, PlayCircle } from "lucide-react";
import { INTENT_CARD, runPhaseCls } from "@/lib/kbLabels";
import type {
  KbChatCard, KbChatForm, KbConfirmCard, KbIntentClarifyCard, KbNextStepOption, KbNextStepsCard,
  KbRunStatusCard,
} from "@/lib/kbTypes";
import { Badge, Button } from "@/components/ui";
import { IntentFormCard } from "@/components/kb/IntentFormCard";
import { IntentConnectionGuide, isConnectionsLink } from "@/components/kb/IntentConnectionGuide";
import { RecheckChips, isRecheckChip } from "@/components/kb/IntentRunCards";
import { ChatApprovalCard } from "@/components/kb/ChatApprovalCard";
import { ChatRunResults } from "@/components/runs/ChatRunResults";

export interface IntentCardsProps {
  cards: KbChatCard[] | null | undefined;
  /** Người dùng chọn một lựa chọn trên thẻ hỏi lại. */
  onPickIntent?: (label: string) => void;
  /** Người dùng gửi thẻ form: nhãn lượt (tiêu đề thẻ) + giá trị (R-1). */
  onSubmitForm?: (title: string, form: KbChatForm) => void;
  /** "Đồng ý"/"Thôi" trên thẻ xác nhận chạy — vắng ⇒ nút bị khoá (bề mặt không chạy được). */
  onConfirm?: (card: KbConfirmCard, decision: "approve" | "cancel") => void;
  /** Chip "Em đăng nhập rồi, kiểm lại" (`recheck:<run_id>`) — vắng ⇒ không vẽ chip. */
  onRecheck?: (option: KbNextStepOption) => void;
  /** Phiếu trên thẻ vừa đổi (đã quyết hoặc bị từ chối ghi) — vắng ⇒ thẻ duyệt chỉ đọc. */
  onApprovalDecided?: () => void | Promise<void>;
  disabled?: boolean;
}

/** Khoá chống trùng theo THẺ: bấm lại cùng thẻ ⇒ server trả đúng lượt đã chạy. */
export function confirmIdempotencyKey(card: KbConfirmCard): string {
  return `kb-${card.turn_id}-${card.plan_hash.replace(/^sha256:/, "").slice(0, 24)}`;
}

export function RunStatusView({ card }: { card: KbRunStatusCard }) {
  // #2374: phiên đăng nhập hết hạn (không phải thiếu kết nối) ⇒ chữ riêng, không thẻ đăng ký PAT.
  const sessionWait = card.phase === "awaiting_login" && card.wait_kind === "session";
  // #2418: chờ phiên của NGƯỜI KHÁC (Monitor đứng tên tra cứu) ⇒ chữ server nêu đúng người phải đăng nhập.
  const status = (
    <div className="flex flex-wrap items-center gap-2 rounded-xl bg-card-2 px-3 py-2 text-sm text-ink"
      data-card="run_status">
      <Badge wrap className={runPhaseCls(card.phase)}>
        {sessionWait && !card.wait_for ? INTENT_CARD.sessionWait : card.status_text}
      </Badge>
      {card.degraded_reason && <span className="text-xs text-muted" data-i18n="user-content">{card.degraded_reason}</span>}
      <Link to={`/runs/${encodeURIComponent(card.run_id)}`}
        className="ml-auto inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline">
        {INTENT_CARD.openRun} <ExternalLink className="h-3 w-3" aria-hidden="true" />
      </Link>
    </div>
  );
  // R-17: lượt chạy chờ người xin đăng ký kết nối cá nhân ⇒ nói rõ phải làm gì.
  if (card.phase !== "awaiting_login" || sessionWait) return status;
  return <div className="flex flex-col gap-2">{status}<IntentConnectionGuide /></div>;
}

/**
 * #2521 (dán ticket ⇒ MỘT phiếu): thẻ xác nhận của quy trình tiếp nhận đã được tự gửi — chỉ một dòng.
 * Nút dự phòng gửi lại ĐÚNG thẻ (cùng khoá chống trùng ⇒ không thành hai lượt) khi tự gửi lỗi / bị ngắt.
 */
function AutoConfirmLine({ card, onConfirm, disabled }: {
  card: KbConfirmCard; onConfirm?: IntentCardsProps["onConfirm"]; disabled?: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm text-muted" data-card="confirm-auto">
      <span>{INTENT_CARD.autoConfirm}</span>
      {onConfirm && (
        <button type="button" disabled={disabled} onClick={() => void onConfirm(card, "approve")}
          className="text-xs font-semibold text-accent hover:underline disabled:opacity-50">
          {INTENT_CARD.autoConfirmRetry}
        </button>
      )}
    </div>
  );
}

function ConfirmView({ card, onConfirm, onSubmitForm, disabled }: {
  card: KbConfirmCard; onConfirm?: IntentCardsProps["onConfirm"];
  onSubmitForm?: IntentCardsProps["onSubmitForm"]; disabled?: boolean;
}) {
  // "Sửa": thẻ đổi thành form điền sẵn (cùng `IntentFormCard` của thẻ thiếu ô); gửi ⇒ lượt chat
  // kế lập kế hoạch lại và trả thẻ xác nhận MỚI — thẻ cũ không còn nút nào (đã được thay).
  const [editing, setEditing] = useState(false);
  const [sent, setSent] = useState(false);
  if (editing && card.edit_form && onSubmitForm) {
    return (
      <div className="flex flex-col gap-2" data-card="confirm-edit">
        <IntentFormCard card={card.edit_form} disabled={disabled}
          onSubmit={(title, form) => { setSent(true); onSubmitForm(title, form); }} />
        {!sent && (
          <Button type="button" variant="ghost" className="self-start"
            onClick={() => setEditing(false)}>{INTENT_CARD.editBack}</Button>
        )}
      </div>
    );
  }
  // Bấm ⇒ hook thay lượt này bằng lượt theo dõi lượt chạy (thẻ `run_status` cập nhật
  // trực tiếp rồi tin kết quả); lỗi trước khi chạy ⇒ hook trả lại thẻ này để bấm lại.
  const busy = !onConfirm || !!disabled;
  return (
    <div className="rounded-xl border border-line bg-card-2 p-3" data-card="confirm">
      <p className="text-sm font-semibold text-ink" data-i18n="user-content">{card.title}</p>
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
        <Button type="button" disabled={busy} onClick={() => onConfirm?.(card, "approve")}
          aria-label={`${card.confirm_label}: ${card.title}`}>
          <PlayCircle className="h-4 w-4" aria-hidden="true" />
          {card.confirm_label}
        </Button>
        <Button type="button" variant="ghost" disabled={busy}
          onClick={() => onConfirm?.(card, "cancel")}>
          {card.cancel_label}
        </Button>
        {card.edit_form && onSubmitForm && (
          <Button type="button" variant="ghost" disabled={busy} onClick={() => setEditing(true)}
            aria-label={`${INTENT_CARD.edit}: ${card.title}`}>
            <Pencil className="h-4 w-4" aria-hidden="true" />
            {INTENT_CARD.edit}
          </Button>
        )}
      </div>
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

function NextStepsView({ card, onRecheck, disabled }: {
  card: KbNextStepsCard; onRecheck?: IntentCardsProps["onRecheck"]; disabled?: boolean;
}) {
  const links = card.options.filter((o) => o.kind === "link" && isPortalPath(o.id));
  // R-17: link tới "Kết nối của tôi" thành thẻ hướng dẫn 3 bước, không chỉ là một chip.
  const connect = links.find((o) => isConnectionsLink(o.id));
  const chips = links.filter((o) => o !== connect);
  // R-8: chip kiểm lại chỉ vẽ khi bề mặt bấm được (chip lạ ⇒ bỏ qua, không đoán).
  const rechecks = onRecheck ? card.options.filter(isRecheckChip) : [];
  if (!links.length && !rechecks.length) return null;
  return (
    <div className="flex flex-col gap-2">
      {connect && <IntentConnectionGuide to={connect.id} />}
      {chips.length > 0 && <NextStepChips links={chips} />}
      {onRecheck && rechecks.length > 0 && (
        <RecheckChips options={rechecks} onRecheck={onRecheck} disabled={disabled} />
      )}
    </div>
  );
}

function NextStepChips({ links }: { links: KbNextStepsCard["options"] }) {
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

export function IntentCards({
  cards, onPickIntent, onSubmitForm, onConfirm, onRecheck, onApprovalDecided, disabled,
}: IntentCardsProps) {
  if (!cards?.length) return null;
  return (
    <div className="mt-3 flex flex-col gap-2">
      {cards.map((card, index) => {
        const key = `${card.card}-${index}`;
        switch (card.card) {
          case "confirm":
            if (card.auto_confirm) return <AutoConfirmLine key={key} card={card} onConfirm={onConfirm} disabled={disabled} />;
            return <ConfirmView key={key} card={card} onConfirm={onConfirm} onSubmitForm={onSubmitForm}
                disabled={disabled} />;
          case "run_status":
            return <RunStatusView key={key} card={card} />;
          case "approval":
            return (
              <ChatApprovalCard key={key} card={card} onDecided={onApprovalDecided}
                disabled={disabled} />
            );
          case "next_steps":
            return (
              <NextStepsView key={key} card={card} onRecheck={onRecheck} disabled={disabled} />
            );
          case "clarify":
            return <ClarifyView key={key} card={card} onPick={onPickIntent} disabled={disabled} />;
          case "form":
            return (
              <IntentFormCard key={`${key}-${card.turn_id}`} card={card} disabled={disabled}
                onSubmit={onSubmitForm} />
            );
          case "run_result":
            return <ChatRunResults key={key} results={card.results} runId={card.run_id} />;
          case "held":
            return null; // the same copy is already the turn's text (`done.reply`)
          default:
            return null;
        }
      })}
    </div>
  );
}
