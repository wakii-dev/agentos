/**
 * Mảnh dùng chung tông Portal (spec work-intake T-19, AD-20/OQ-19) của "Việc của tôi", chi tiết phiếu và màn Quản lý:
 * nhãn trạng thái / làn / mức trùng, chip trạng thái, dòng thời gian, danh sách tệp, kết quả kiểm trùng và nút
 * "Bắt đầu dạy việc" (điều phối ở `useTeachBridge`). Token ngữ nghĩa, không palette thô, không lớp `.wi-*` (P4).
 */
import { Download } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, ErrorNote } from "@/components/ui";
import { enumLabel } from "@/lib/enumLabel";
import { fmtBytes, fmtDateTime } from "@/lib/format";
import { defineMessages, t } from "@/lib/i18n";
import { useInfiniteQuery, useQuery, type QueryKey } from "@tanstack/react-query";
import { formatApiError } from "@/lib/teachErrors";
import { WORK_INTAKE_KEYS, workIntakeApi } from "@/lib/workIntakeApi";
import type {
  DuplicateCheck, WorkIntakeAttachment, WorkIntakeDuplicateAck, WorkIntakeEvent, WorkIntakeEventKind, WorkIntakePage,
  WorkIntakeStatus,
} from "@/lib/workIntakeTypes";
import type { TeachBridge } from "@/components/workIntake/useTeachBridge";

export const STATUS_LABELS = defineMessages({
  draft: { id: "work.intake.status.draft", defaultMessage: "Bản nháp", description: "Trạng thái phiếu: đang kể, chưa gửi" },
  asking: { id: "work.intake.status.asking", defaultMessage: "Đang xác nhận", description: "Trạng thái phiếu: đang trả lời câu hỏi / phiếu 6 RÕ" },
  submitted: { id: "work.intake.status.submitted", defaultMessage: "Đã gửi", description: "Trạng thái phiếu: đã gửi, chờ team nhận" },
  triaging: { id: "work.intake.status.triaging", defaultMessage: "Đang xem xét", description: "Trạng thái phiếu: team đang xem" },
  need_info: { id: "work.intake.status.need-info", defaultMessage: "Cần thêm thông tin", description: "Trạng thái phiếu: team hỏi thêm người gửi" },
  approved: { id: "work.intake.status.approved", defaultMessage: "Đã duyệt", description: "Trạng thái phiếu: team đã duyệt" },
  in_build: { id: "work.intake.status.in-build", defaultMessage: "Đang dạy việc", description: "Trạng thái phiếu: đã nối phiên Dạy việc" },
  live: { id: "work.intake.status.live", defaultMessage: "Đang chạy", description: "Trạng thái phiếu: quy trình đã chạy thật" },
  rejected: { id: "work.intake.status.rejected", defaultMessage: "Từ chối", description: "Trạng thái phiếu: team từ chối" },
  duplicate: { id: "work.intake.status.duplicate", defaultMessage: "Trùng việc khác", description: "Trạng thái phiếu: team đánh dấu trùng" },
  withdrawn: { id: "work.intake.status.withdrawn", defaultMessage: "Đã rút", description: "Trạng thái phiếu: người gửi rút lại" },
});

export const LANE_LABELS = defineMessages({
  teach: { id: "work.intake.lane.teach", defaultMessage: "Dạy việc", description: "Làn xử lý: chuyển sang Dạy việc" },
  factory: { id: "work.intake.lane.factory", defaultMessage: "Team AI dựng", description: "Làn xử lý: team AI tự dựng quy trình" },
  kb: { id: "work.intake.lane.kb", defaultMessage: "Kho tri thức", description: "Làn xử lý: giải bằng kho tri thức (hỏi đáp)" },
  not_fit: { id: "work.intake.lane.not-fit", defaultMessage: "Không phù hợp", description: "Làn xử lý: việc không hợp với Oshin số" },
});

export const DUP_LABELS = defineMessages({
  none: { id: "work.intake.dup.none", defaultMessage: "Không trùng", description: "Mức trùng: không thấy việc giống" },
  possible: { id: "work.intake.dup.possible", defaultMessage: "Có thể trùng", description: "Mức trùng: có việc khá giống" },
  strong: { id: "work.intake.dup.strong", defaultMessage: "Rất giống", description: "Mức trùng: có việc rất giống" },
  unavailable: { id: "work.intake.dup.unavailable", defaultMessage: "Chưa kiểm được", description: "Kiểm trùng không chạy được (dịch vụ lỗi)" },
});

const EVENT_LABELS = defineMessages({
  created: { id: "work.intake.event.created", defaultMessage: "Tạo phiếu", description: "Sự kiện dòng thời gian: tạo bản nháp" },
  status_changed: { id: "work.intake.event.status-changed", defaultMessage: "Đổi trạng thái", description: "Sự kiện dòng thời gian: đổi trạng thái" },
  reply: { id: "work.intake.event.reply", defaultMessage: "Lời nhắn", description: "Sự kiện dòng thời gian: lời nhắn / trả lời" },
  duplicate_checked: { id: "work.intake.event.duplicate-checked", defaultMessage: "Kiểm trùng", description: "Sự kiện dòng thời gian: chạy kiểm trùng" },
  duplicate_ack: { id: "work.intake.event.duplicate-ack", defaultMessage: "Xác nhận kết quả kiểm trùng", description: "Sự kiện dòng thời gian: người gửi trả lời thẻ trùng" },
  lane_set: { id: "work.intake.event.lane-set", defaultMessage: "Chọn làn xử lý", description: "Sự kiện dòng thời gian: team chọn làn" },
  teach_linked: { id: "work.intake.event.teach-linked", defaultMessage: "Nối phiên Dạy việc", description: "Sự kiện dòng thời gian: đã nối phiên Dạy việc" },
  live_linked: { id: "work.intake.event.live-linked", defaultMessage: "Nối quy trình đang chạy", description: "Sự kiện dòng thời gian: đã nối quy trình chạy thật" },
  updated: { id: "work.intake.event.updated", defaultMessage: "Cập nhật thông tin phiếu", description: "Sự kiện dòng thời gian: team sửa thông tin quản lý của phiếu (người phụ trách, người dạy…) (D22)" },
}) satisfies Record<WorkIntakeEventKind, unknown>;

const ACTOR_LABELS = defineMessages({
  submitter: { id: "work.intake.actor.submitter", defaultMessage: "Người gửi", description: "Người thực hiện trên dòng thời gian: người gửi phiếu" },
  team: { id: "work.intake.actor.team", defaultMessage: "Team AI", description: "Người thực hiện trên dòng thời gian: team xử lý" },
  system: { id: "work.intake.actor.system", defaultMessage: "Hệ thống", description: "Người thực hiện trên dòng thời gian: hệ thống" },
});

const CHOICE_LABELS = defineMessages({
  proceed_different: { id: "work.intake.dup-choice.proceed-different", defaultMessage: "Việc khác, gửi tiếp", description: "Lựa chọn của người gửi trên thẻ trùng" },
  use_existing: { id: "work.intake.dup-choice.use-existing", defaultMessage: "Dùng việc đã có", description: "Lựa chọn của người gửi trên thẻ trùng" },
  merge_into: { id: "work.intake.dup-choice.merge-into", defaultMessage: "Gộp vào việc đã có", description: "Lựa chọn của người gửi trên thẻ trùng" },
});

const MSG = defineMessages({
  timeline: { id: "work.intake.portal.timeline", defaultMessage: "Dòng thời gian", description: "Tiêu đề khối dòng thời gian của phiếu" },
  statusMove: { id: "work.intake.portal.status-move", defaultMessage: "{from} → {to}", description: "Dòng phụ sự kiện đổi trạng thái; {from},{to} = nhãn trạng thái" },
  files: { id: "work.intake.portal.files", defaultMessage: "Tệp đính kèm", description: "Tiêu đề khối tệp đính kèm" },
  noFiles: { id: "work.intake.portal.no-files", defaultMessage: "Chưa có tệp nào.", description: "Khi phiếu không có tệp" },
  expired: { id: "work.intake.portal.expired", defaultMessage: "{count} tệp đã hết hạn lưu giữ và bị xoá.", description: "Số tệp đã xoá theo hạn lưu giữ" },
  download: { id: "work.intake.portal.download", defaultMessage: "Tải {name} ({size})", description: "aria-label link tải tệp; {name} = tên tệp, {size} = dung lượng" },
  dupHeading: { id: "work.intake.portal.dup-heading", defaultMessage: "Kết quả kiểm trùng", description: "Tiêu đề khối kết quả kiểm trùng" },
  dupNone: { id: "work.intake.portal.dup-none", defaultMessage: "Chưa kiểm trùng.", description: "Khi phiếu chưa có lần kiểm trùng" },
  dupCandidate: { id: "work.intake.portal.dup-candidate", defaultMessage: "{name} · {unit} · độ giống {score}", description: "Một ứng viên trùng; {score} = phần trăm hoặc —" },
  dupAck: { id: "work.intake.portal.dup-ack", defaultMessage: "Người gửi chọn: {choice}", description: "Câu trả lời của người gửi trên thẻ trùng" },
  bridgeStart: { id: "work.intake.bridge.start", defaultMessage: "Bắt đầu dạy việc", description: "Nút mở phiên Dạy việc từ phiếu đã duyệt (làn Dạy việc)" },
  bridgeRunning: { id: "work.intake.bridge.running", defaultMessage: "Đang chuẩn bị phiên dạy việc…", description: "Nút Bắt đầu dạy việc khi đang chạy 4 bước" },
  bridgeOpen: { id: "work.intake.bridge.open-session", defaultMessage: "Mở phiên ở Dạy việc", description: "Link mở phiên dạy việc đã tạo khi bước sau lỗi" },
  more: { id: "work.intake.list.more", defaultMessage: "Xem thêm", description: "Nút tải trang kế (cursor)" },
  moreLoading: { id: "work.intake.list.more-loading", defaultMessage: "Đang tải thêm…", description: "Nút Xem thêm khi đang tải" },
  moreError: { id: "work.intake.list.more-error", defaultMessage: "Không tải thêm được — thử lại.", description: "Lỗi tải trang kế" },
});

const NEUTRAL = "bg-card-2 text-muted";
const STATUS_TONE: Partial<Record<WorkIntakeStatus, string>> = {
  submitted: "bg-status-info-bg text-status-info",
  triaging: "bg-status-info-bg text-status-info",
  need_info: "bg-status-warn-bg text-status-warn",
  approved: "bg-status-ok-bg text-status-ok",
  in_build: "bg-status-info-bg text-status-info",
  live: "bg-status-ok-bg text-status-ok",
  rejected: "bg-status-err-bg text-status-err",
};

/** Một vòng tải theo cursor cho cả hai danh sách (`/mine`, `/manage`): trang đầu theo khoá, "Xem thêm" theo `next_cursor`. */
export function useIntakePages(queryKey: QueryKey, fetchPage: (cursor: string | null) => Promise<WorkIntakePage>) {
  const list = useInfiniteQuery({
    queryKey,
    queryFn: ({ pageParam }) => fetchPage(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => (last.has_more ? last.next_cursor ?? undefined : undefined),
  });
  return { list, items: (list.data?.pages ?? []).flatMap((p) => p.items) };
}

export function LoadMore({ list }: { list: ReturnType<typeof useIntakePages>["list"] }) {
  return (
    <>
      {list.isFetchNextPageError && <div className="mt-3"><ErrorNote message={formatApiError(list.error, t(MSG.moreError))} /></div>}
      {list.hasNextPage && (
        <div className="mt-4 flex justify-center">
          <Button variant="ghost" onClick={() => void list.fetchNextPage()} disabled={list.isFetchingNextPage}>
            {list.isFetchingNextPage ? t(MSG.moreLoading) : t(MSG.more)}
          </Button>
        </div>
      )}
    </>
  );
}

export const TH = "px-4 py-2.5 font-medium";
export const TD = "px-4 py-2.5";

/** `GET /work-intake/settings` (làn, bảng chuyển trạng thái — server là một nguồn) qua khoá query chung. */
export function useWorkIntakeSettings() {
  return useQuery({ queryKey: WORK_INTAKE_KEYS.settings, queryFn: () => workIntakeApi.settings(), staleTime: 5 * 60 * 1000 });
}

export const statusLabel = (s: string | null | undefined): string => enumLabel(STATUS_LABELS, s, "STATUS_LABELS");
export const laneLabel = (l: string | null | undefined): string => enumLabel(LANE_LABELS, l, "LANE_LABELS");
export const dupLabel = (d: string | null | undefined): string => enumLabel(DUP_LABELS, d, "DUP_LABELS");

export function IntakeStatusBadge({ status }: { status: WorkIntakeStatus }) {
  return <Badge className={STATUS_TONE[status] ?? NEUTRAL} data-status={status}>{statusLabel(status)}</Badge>;
}

export const SECTION_CLS = "flex flex-col gap-2 rounded-2xl border border-line bg-card p-4";
export const INPUT_CLS =
  "rounded-xl border border-line bg-card-2 px-3 py-2 text-sm text-ink transition " +
  "focus:outline-none focus-visible:border-accent focus-visible:ring-2 focus-visible:ring-accent";

export function IntakeTimeline({ events }: { events: WorkIntakeEvent[] }) {
  return (
    <section aria-labelledby="wi-timeline" className={SECTION_CLS}>
      <h2 id="wi-timeline" className="text-sm font-semibold text-ink">{t(MSG.timeline)}</h2>
      <ol className="flex flex-col gap-3 border-l border-line pl-4">
        {events.map((e) => (
          <li key={e.event_id} data-kind={e.kind} className="relative">
            <span className="absolute -left-[1.3rem] top-1.5 h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
            <div className="flex flex-wrap items-baseline gap-x-2 text-sm">
              <span className="font-medium text-ink">{enumLabel(ACTOR_LABELS, e.actor_kind, "ACTOR_LABELS")}</span>
              <span className="text-ink">{enumLabel(EVENT_LABELS, e.kind, "EVENT_LABELS")}</span>
              {e.to_status && (
                <span className="text-muted">
                  {e.from_status ? t(MSG.statusMove, { from: statusLabel(e.from_status), to: statusLabel(e.to_status) }) : statusLabel(e.to_status)}
                </span>
              )}
              <time dateTime={e.created_at} className="text-xs text-muted">{fmtDateTime(e.created_at)}</time>
            </div>
            {e.body && (
              <p className="mt-1 whitespace-pre-wrap break-words rounded-xl bg-card-2 px-3 py-2 text-sm text-ink [overflow-wrap:anywhere]" data-i18n="user-content">
                {e.body}
              </p>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

export function IntakeAttachments({ intakeId, files, expired }: { intakeId: string; files: WorkIntakeAttachment[]; expired: number }) {
  return (
    <section aria-labelledby="wi-files" className={SECTION_CLS}>
      <h2 id="wi-files" className="text-sm font-semibold text-ink">{t(MSG.files)}</h2>
      {files.length === 0 && <p className="text-sm text-muted">{t(MSG.noFiles)}</p>}
      <ul className="flex flex-wrap gap-2">
        {files.map((f) => (
          <li key={f.attachment_id}>
            <a
              href={workIntakeApi.attachmentUrl(intakeId, f.attachment_id)} download={f.file_name}
              aria-label={t(MSG.download, { name: f.file_name, size: fmtBytes(f.size_bytes) })}
              className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-card-2 px-2.5 py-1 text-xs text-ink hover:border-accent/35"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span data-i18n="user-content">{f.file_name}</span>
              <span className="text-muted">{fmtBytes(f.size_bytes)}</span>
            </a>
          </li>
        ))}
      </ul>
      {expired > 0 && <p className="text-xs text-muted">{t(MSG.expired, { count: expired })}</p>}
    </section>
  );
}

const pct = (v: number | null): string => (v == null ? "—" : `${Math.round(v * 100)}%`);

export function DuplicateResult({ check, ack }: { check: DuplicateCheck | null; ack: WorkIntakeDuplicateAck | null }) {
  return (
    <section aria-labelledby="wi-dup" className={SECTION_CLS}>
      <h2 id="wi-dup" className="text-sm font-semibold text-ink">{t(MSG.dupHeading)}</h2>
      {!check && <p className="text-sm text-muted">{t(MSG.dupNone)}</p>}
      {check && (
        <>
          <p className="text-sm text-ink">
            <Badge className={check.status === "unavailable" || check.level !== "none" ? "bg-status-warn-bg text-status-warn" : NEUTRAL}>
              {dupLabel(check.status === "unavailable" ? "unavailable" : check.level)}
            </Badge>{" "}
            <time dateTime={check.checked_at} className="text-xs text-muted">{fmtDateTime(check.checked_at)}</time>
          </p>
          {check.note && <p className="text-sm text-muted" data-i18n="user-content">{check.note}</p>}
          <ul className="flex flex-col gap-1 text-sm text-ink">
            {check.candidates.map((c) => (
              <li key={`${c.kind}:${c.ref}`} data-i18n="user-content">
                {t(MSG.dupCandidate, { name: c.name, unit: c.tenant_name ?? c.tenant_id, score: pct(c.similarity) })}
              </li>
            ))}
          </ul>
        </>
      )}
      {ack && <p className="text-sm text-ink">{t(MSG.dupAck, { choice: enumLabel(CHOICE_LABELS, ack.choice, "CHOICE_LABELS") })}</p>}
    </section>
  );
}

/** Nút cầu nối (một bản cho cả hai màn): ẩn khi luật cầu nối không cho, tắt kèm lý do khi đã biết thiếu quyền. */
export function TeachBridgeButton({ bridge }: { bridge: TeachBridge }) {
  if (!bridge.visible) return null;
  const reasonId = "wi-bridge-reason";
  return (
    <div className="flex flex-col gap-2">
      <div>
        <Button
          type="button" onClick={() => void bridge.start()} disabled={bridge.disabledReason !== null || bridge.running}
          aria-describedby={bridge.disabledReason ? reasonId : undefined}
        >
          {bridge.running ? t(MSG.bridgeRunning) : t(MSG.bridgeStart)}
        </Button>
      </div>
      {bridge.disabledReason && <p id={reasonId} className="text-sm text-status-warn">{bridge.disabledReason}</p>}
      {bridge.error && <ErrorNote message={bridge.error} />}
      {bridge.error && bridge.sessionId && (
        <Link to={bridge.sessionPath(bridge.sessionId)} className="text-sm font-semibold text-accent hover:underline">
          {t(MSG.bridgeOpen)}
        </Link>
      )}
    </div>
  );
}
