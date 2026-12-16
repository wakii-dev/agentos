/**
 * Tab "Chạy lỗi" của trang Phiếu duyệt (spec approvals-rejected-block-failed-runs R-4, R-5):
 * danh sách các lần chạy tự động của ticket bị lỗi hệ thống, mới nhất trước.
 *
 * Mỗi dòng: mã ticket (link Jira khi môi trường có cấu hình), tên quy trình, thời điểm, chip loại
 * lỗi, câu tóm tắt ghép từ MÃ lỗi (không chép câu của upstream), và — với lỗi chờ người — hướng dẫn
 * xử lý kèm link «Kết nối của tôi» (`connectionsPathFor`). «Chi tiết» ai thấy dòng cũng bấm được;
 * «Chạy lại» / «Đã xử lý tay» chỉ hiện khi server báo `can_act` (R-5g), server vẫn là cổng cuối (403).
 *
 * Dữ liệu qua `failedRunsApi` + TanStack Query, cùng khoá `FAILED_RUNS_KEY` với viên đếm trên tab của
 * trang (một lần gọi). Dòng `rerun_requested` / `resolved_*` biến khỏi danh sách sau khi làm mới.
 */
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { SearchBox } from "@/components/SearchBox";
import { FILTER_MSG } from "@/components/approvals/ApprovalFilterBar.messages";
import { FailedRunDetailDialog } from "@/components/approvals/FailedRunDetailDialog";
import { FailedRunResolveDialog } from "@/components/approvals/FailedRunResolveDialog";
import {
  FAILED_MSG, actionErrorMessage, failedRunRerunOutcome, failedRunSummary,
} from "@/components/approvals/FailedRunsPanel.messages";
import { connectionsPathFor } from "@/lib/approvalActorReadiness";
import { listLoadErrorMessage } from "@/lib/approvalsApi";
import { fmtDateTime } from "@/lib/format";
import { ApiError } from "@/lib/http";
import { t, tNode } from "@/lib/i18n";
import { FAILED_RUNS_KEY, failedRunsApi, type FailedRunItem, type FailedRunKind } from "@/lib/failedRunsApi";

const LINK_CLASS =
  "rounded font-medium underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent";

/** Hướng dẫn xử lý của lỗi chờ người (OQ-2); `null` khi dòng không có `hint_code`. */
function failedRunHint(item: FailedRunItem) {
  if (item.hint_code === "pat") {
    return tNode(item.hint_person ? FAILED_MSG.hintPatPerson : FAILED_MSG.hintPat, {
      person: item.hint_person ?? "",
      system: item.hint_system || t(FAILED_MSG.hintSystemFallback),
      link: (chunks) => (
        <Link to={connectionsPathFor(item.hint_system ?? "")} className={LINK_CLASS}>{chunks}</Link>
      ),
    });
  }
  if (item.hint_code === "sso") {
    return t(item.hint_person ? FAILED_MSG.hintSsoPerson : FAILED_MSG.hintSso, { person: item.hint_person ?? "" });
  }
  return null;
}

function TicketKey({ item }: { item: FailedRunItem }) {
  // Chỉ http(s): đường dẫn do cấu hình môi trường sinh ra, vẫn không đưa scheme lạ vào href.
  if (!item.ticket_url || !/^https?:\/\//i.test(item.ticket_url)) {
    return <span className="font-semibold text-ink">{item.item_key}</span>;
  }
  return (
    <a
      href={item.ticket_url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={t(FAILED_MSG.ticketLink, { key: item.item_key })}
      className="inline-flex items-center gap-1 rounded font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
    >
      {item.item_key}
      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
    </a>
  );
}

function FailedRunRow({ item, rerunning, onDetail, onRerun, onResolve }: {
  item: FailedRunItem;
  rerunning: boolean;
  onDetail: () => void;
  onRerun: () => void;
  onResolve: () => void;
}) {
  const person = item.hint_code !== null;
  const review = item.kind === "needs_review";
  const hint = failedRunHint(item);
  const rerunOutcome = failedRunRerunOutcome(item);
  return (
    <li className="rounded-2xl border border-line bg-card p-4 shadow-[var(--shadow-card)]" data-testid="failed-run-row">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <TicketKey item={item} />
        <span className="text-muted" data-i18n="user-content">
          · {t(FAILED_MSG.workflow, { name: item.workflow_name || item.workflow_id })} · {fmtDateTime(item.created_at)}
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-start gap-2 text-sm text-ink">
        <Badge className={review || person ? "bg-status-warn-bg text-status-warn" : "bg-status-err-bg text-status-err"}>
          {t(review ? FAILED_MSG.chipReview : person ? FAILED_MSG.chipPerson : FAILED_MSG.chipSystem)}
        </Badge>
        <span className="min-w-0 break-words [overflow-wrap:anywhere]">{failedRunSummary(item)}</span>
      </div>
      {rerunOutcome && (
        <p className="mt-1 break-words text-sm text-status-warn">{rerunOutcome}</p>
      )}
      {hint && (
        <p className="mt-2 rounded-xl bg-status-warn-bg px-3 py-2 text-sm leading-6 text-status-warn" data-i18n="user-content">
          {hint}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="ghost" onClick={onDetail} aria-label={t(FAILED_MSG.detailAria, { key: item.item_key })}>
          {t(FAILED_MSG.detail)}
        </Button>
        {item.can_act && (
          <>
            <Button variant="ghost" disabled={rerunning} onClick={onRerun}
              aria-label={t(FAILED_MSG.rerunAria, { key: item.item_key })}>
              {rerunning ? t(FAILED_MSG.sending) : t(FAILED_MSG.rerun)}
            </Button>
            <Button variant="ghost" onClick={onResolve}
              aria-label={t(FAILED_MSG.resolveAria, { key: item.item_key })}>
              {t(FAILED_MSG.resolve)}
            </Button>
          </>
        )}
      </div>
    </li>
  );
}

type KindChoice = FailedRunKind | "all";
const KIND_OPTIONS: { value: KindChoice; label: () => string }[] = [
  { value: "all", label: () => t(FAILED_MSG.filterAll) },
  { value: "system", label: () => t(FAILED_MSG.chipSystem) },
  { value: "needs_review", label: () => t(FAILED_MSG.chipReview) },
];

/** Bộ lọc loại dòng (#2489, R-1). `?kind=needs_review|system` là nguồn (spec portal-topbar-dashboard-overview R-6); "Tất cả" bỏ lọc. */
function KindFilter({ value, onChange }: { value: KindChoice; onChange: (v: KindChoice) => void }) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label={t(FAILED_MSG.filterAria)}>
      {KIND_OPTIONS.map((opt) => (
        <Button key={opt.value} variant={value === opt.value ? "primary" : "ghost"} aria-pressed={value === opt.value}
          onClick={() => onChange(opt.value)} data-testid={`failed-kind-${opt.value}`}>
          {opt.label()}
        </Button>
      ))}
    </div>
  );
}

export function FailedRunsPanel() {
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: FAILED_RUNS_KEY, queryFn: failedRunsApi.list });
  const [detail, setDetail] = useState<FailedRunItem | null>(null);
  const [resolving, setResolving] = useState<FailedRunItem | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const rawKind = params.get("kind");
  const kind: KindChoice = rawKind === "system" || rawKind === "needs_review" ? rawKind : "all";
  const setKind = (next: KindChoice) => setParams((prev) => {
    const out = new URLSearchParams(prev);
    if (next === "all") out.delete("kind");
    else out.set("kind", next);
    return out;
  }, { replace: true });
  const [query, setQuery] = useState("");
  const reload = () => queryClient.invalidateQueries({ queryKey: FAILED_RUNS_KEY });

  const rerun = useMutation({
    mutationFn: (item: FailedRunItem) => failedRunsApi.rerun(item.id),
    onSuccess: (_result, item) => {
      setError("");
      setNotice(t(FAILED_MSG.rerunDone, { key: item.item_key }));
      void reload();
    },
    onError: (err) => {
      setNotice("");
      setError(actionErrorMessage(err));
      // 409/404: dòng không còn mở (đã chạy lại / đã xử lý / bị thay) ⇒ đọc lại để danh sách nói đúng.
      if (err instanceof ApiError && (err.status === 409 || err.status === 404)) void reload();
    },
  });

  const all = list.data ?? [];
  const needle = query.trim().toLowerCase();
  const items = all.filter((item) =>
    (kind === "all" || (item.kind ?? "system") === kind)
    && (!needle || item.item_key.toLowerCase().includes(needle)));
  return (
    <>
      {notice && (
        <p className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">{notice}</p>
      )}
      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      {list.isLoading && <Spinner label={t(FAILED_MSG.loading)} />}
      {list.isError && <ErrorNote message={listLoadErrorMessage(list.error)} />}
      {all.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <KindFilter value={kind} onChange={setKind} />
          <SearchBox
            className="w-full sm:w-64"
            label={t(FAILED_MSG.searchLabel)}
            hideLabel
            value={query}
            onChange={setQuery}
            placeholder={t(FILTER_MSG.searchPlaceholder)}
          />
        </div>
      )}
      {!list.isLoading && !list.isError && all.length === 0 && (
        <EmptyState title={t(FAILED_MSG.empty)} hint={t(FAILED_MSG.emptyHint)} />
      )}
      {all.length > 0 && items.length === 0 && <EmptyState title={t(FAILED_MSG.emptyFiltered)} />}
      {items.length > 0 && (
        <ul className="flex flex-col gap-2" aria-label={t(FAILED_MSG.listAria)}>
          {items.map((item) => (
            <FailedRunRow
              key={item.id}
              item={item}
              rerunning={rerun.isPending && rerun.variables?.id === item.id}
              onDetail={() => setDetail(item)}
              onRerun={() => { setNotice(""); setError(""); rerun.mutate(item); }}
              onResolve={() => { setNotice(""); setError(""); setResolving(item); }}
            />
          ))}
        </ul>
      )}
      {detail && <FailedRunDetailDialog item={detail} onClose={() => setDetail(null)} />}
      {resolving && (
        <FailedRunResolveDialog
          item={resolving}
          onClose={() => setResolving(null)}
          onResolved={(done) => {
            setResolving(null);
            setNotice(t(FAILED_MSG.resolveDone, { key: done.item_key }));
          }}
        />
      )}
    </>
  );
}
