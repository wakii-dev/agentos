/**
 * Chi tiết một phiếu "Đăng ký Oshin số" cho người gửi / người dạy / PIC (spec work-intake T-19, `/work-intake/:id`):
 * đầu phiếu, lời kể tóm tắt, tệp, phiếu 6 RÕ chỉ đọc (chữ của server, D8), sơ đồ luồng, kết quả kiểm trùng, dòng
 * thời gian. Người gửi: rút phiếu (khi bảng chuyển trạng thái của server cho phép) và trả lời khi `need_info`.
 * Nút "Bắt đầu dạy việc" qua `useTeachBridge` (người dạy / người gửi, RV3-1). Phần chỉ đọc (`IntakeReadOnly`) và
 * khung lỗi tải (`IntakeLoadError`) dùng lại ở `ManageDetail` — không hai bản.
 */
import { useId, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { NoPermission } from "@/components/NoPermission";
import { Badge, Button, EmptyState, ErrorNote, Spinner } from "@/components/ui";
import { fmtDate } from "@/lib/format";
import { ApiError } from "@/lib/http";
import { navLabel, WORK_INTAKE_MINE_PATH } from "@/lib/nav";
import { currentLocale, defineMessages, INTL_TAG, t } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { useCapabilitySet } from "@/lib/useCapability";
import { WORK_INTAKE_KEYS, workIntakeApi } from "@/lib/workIntakeApi";
import type { WorkIntake, WorkIntakeDetail, SixRoField } from "@/lib/workIntakeTypes";
import { IntakeFlowDiagram } from "@/components/workIntake/IntakeFlowDiagram";
import { sixClearConfirmLabel } from "@/components/workIntake/SixClearRail";
import { useTeachBridge } from "@/components/workIntake/useTeachBridge";
import {
  modePicLabel, needLabel, perLabel, rowWorkplaceLabel, runLabel, sixClearGroupOf, sixClearGroupTitle, sixClearLabel, sixClearTag,
  whereLabelForMode, type SixClearGroup,
} from "@/components/workIntake/workIntakeCopy";
import { formatHours, stepActions, SUBMITTER_EDITABLE, type IntakeModelInput } from "@/components/workIntake/workIntakeModel";
import { normalizeStory } from "@/components/workIntake/workIntakeReducer";
import {
  DuplicateResult, INPUT_CLS, IntakeAttachments, IntakeStatusBadge, IntakeTimeline, SECTION_CLS, TeachBridgeButton,
  useWorkIntakeSettings,
} from "@/components/workIntake/workIntakePortal";

const MSG = defineMessages({
  loading: { id: "work.intake.detail.loading", defaultMessage: "Đang tải phiếu…", description: "Spinner tải chi tiết phiếu" },
  loadError: { id: "work.intake.detail.load-error", defaultMessage: "Không tải được phiếu.", description: "Lỗi tải chi tiết phiếu" },
  notFound: { id: "work.intake.detail.not-found", defaultMessage: "Không tìm thấy phiếu", description: "Tiêu đề khi phiếu không tồn tại hoặc không được xem" },
  notFoundHint: { id: "work.intake.detail.not-found-hint", defaultMessage: "Phiếu có thể đã bị xoá, hoặc tài khoản này không được xem phiếu.", description: "Gợi ý dưới tiêu đề không tìm thấy phiếu" },
  noCode: { id: "work.intake.detail.no-code", defaultMessage: "Bản nháp", description: "Thay mã phiếu khi phiếu chưa gửi (chưa có mã OS-xxxx)" },
  continueStory: { id: "work.intake.detail.continue", defaultMessage: "Tiếp tục kể việc", description: "Link mở lại form kể việc của bản nháp" },
  story: { id: "work.intake.detail.story", defaultMessage: "Lời kể", description: "Tiêu đề khối lời kể tóm tắt" },
  step: { id: "work.intake.detail.step", defaultMessage: "Bước {n}: {where}", description: "Tiêu đề một bước; {n} = số thứ tự, {where} = nơi làm" },
  haveAfter: { id: "work.intake.detail.have-after", defaultMessage: "Có trong tay sau bước: {value}", description: "Kết quả của một bước" },
  volume: { id: "work.intake.detail.volume", defaultMessage: "{n} lần mỗi {per}, {minutes} phút mỗi lần", description: "Khối lượng việc; {per} = ngày/tuần/tháng" },
  hours: { id: "work.intake.detail.hours", defaultMessage: "Khoảng {hours} giờ mỗi tháng", description: "Số giờ mỗi tháng do server tính" },
  workplace: { id: "work.intake.detail.workplace", defaultMessage: "Nơi làm", description: "Nhãn dòng nơi làm (chế độ + chuỗi) của phiếu" },
  volumeLabel: { id: "work.intake.detail.volume-label", defaultMessage: "Khối lượng", description: "Nhãn dòng khối lượng việc" },
  extra: { id: "work.intake.detail.extra", defaultMessage: "Ghi chú thêm", description: "Nhãn ghi chú thêm của lời kể" },
  sixRo: { id: "work.intake.detail.six-ro", defaultMessage: "Phiếu 6 RÕ", description: "Tiêu đề khối phiếu 6 RÕ chỉ đọc" },
  stale: { id: "work.intake.detail.stale", defaultMessage: "Lời kể đã đổi sau khi ô này được sửa", description: "Ghi chú ô 6 RÕ có cờ stale" },
  flow: { id: "work.intake.detail.flow", defaultMessage: "Sơ đồ luồng", description: "Tiêu đề khối sơ đồ luồng" },
  withdraw: { id: "work.intake.detail.withdraw", defaultMessage: "Rút phiếu", description: "Nút rút phiếu của người gửi" },
  withdrawReason: { id: "work.intake.detail.withdraw-reason", defaultMessage: "Lý do rút (tuỳ chọn)", description: "Nhãn ô lý do rút phiếu" },
  withdrawConfirm: { id: "work.intake.detail.withdraw-confirm", defaultMessage: "Xác nhận rút phiếu", description: "Nút xác nhận rút phiếu" },
  cancel: { id: "work.intake.detail.cancel", defaultMessage: "Huỷ", description: "Nút huỷ thao tác" },
  reply: { id: "work.intake.detail.reply", defaultMessage: "Trả lời team AI", description: "Nhãn ô trả lời khi phiếu cần thêm thông tin" },
  send: { id: "work.intake.detail.send", defaultMessage: "Gửi trả lời", description: "Nút gửi trả lời" },
  replyHint: { id: "work.intake.detail.reply-hint", defaultMessage: "Trả lời chỉ gửi lời nhắn cho team AI, phiếu vẫn ở trạng thái \"Cần thêm thông tin\". Để gửi lại phiếu cho team, sửa phiếu rồi bấm \"{button}\" ở bước Phiếu 6 RÕ.", description: "Dòng dưới ô trả lời khi need_info (D29/D36): trả lời không gửi lại phiếu; {button} = tên nút xác nhận của bước 3" },
  replyHintLink: { id: "work.intake.detail.reply-hint-link", defaultMessage: "Mở Phiếu 6 RÕ để gửi lại", description: "Link từ chi tiết phiếu (need_info) sang bước 3 để gửi lại phiếu cho team AI (D36)" },
  actionError: { id: "work.intake.detail.action-error", defaultMessage: "Không thực hiện được — vui lòng thử lại.", description: "Lỗi chung của thao tác trên phiếu" },
});

/** `WorkIntakeDetail` ⇒ đầu vào sơ đồ luồng (cùng model của form). */
export function toModelInput(detail: WorkIntakeDetail): IntakeModelInput {
  const mode = detail.intake.workplace_mode;
  return {
    mode, title: detail.intake.title, story: normalizeStory(detail.story, mode), files: detail.attachments,
    questions: detail.askback.questions, answers: Object.fromEntries(detail.askback.answers.map((a) => [a.question_id, a])),
  };
}

function Row({ label, value }: { label: string; value: string }) {
  if (!value.trim()) return null;
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
      <dt className="text-xs font-medium text-muted sm:w-48 sm:shrink-0">{label}</dt>
      <dd className="whitespace-pre-wrap break-words text-sm text-ink" data-i18n="user-content">{value}</dd>
    </div>
  );
}

function StorySummary({ detail }: { detail: WorkIntakeDetail }) {
  const mode = detail.intake.workplace_mode;
  const story = normalizeStory(detail.story, mode);
  const v = story.volume;
  const volume = v.n != null && v.minutes != null && v.per ? t(MSG.volume, { n: v.n, per: perLabel(v.per), minutes: v.minutes }) : "";
  const hours = detail.hours_per_month != null ? t(MSG.hours, { hours: formatHours(detail.hours_per_month, INTL_TAG[currentLocale()]) }) : "";
  const run = story.run_mode.kind ? [runLabel(story.run_mode.kind), story.run_mode.detail].filter(Boolean).join(" · ") : "";
  return (
    <section aria-labelledby="wi-story" className={SECTION_CLS}>
      <h2 id="wi-story" className="text-sm font-semibold text-ink">{t(MSG.story)}</h2>
      <ol className="flex flex-col gap-3">
        {story.steps.map((s, i) => (
          <li key={s.key} className="rounded-xl bg-card-2 px-3 py-2">
            <p className="text-sm font-medium text-ink">
              {t(MSG.step, { n: i + 1, where: s.where ? whereLabelForMode(s.where, mode) : "—" })}
              {s.system_name && <span className="text-muted" data-i18n="user-content"> · {s.system_name}</span>}
            </p>
            <ol className="mt-1 list-decimal pl-5 text-sm text-ink">
              {stepActions(s).map((a, j) => <li key={j} data-i18n="user-content">{a}</li>)}
            </ol>
            {s.have_after && <p className="mt-1 text-xs text-muted">{t(MSG.haveAfter, { value: s.have_after })}</p>}
          </li>
        ))}
      </ol>
      <dl className="flex flex-col gap-2">
        <Row label={t(MSG.workplace)} value={rowWorkplaceLabel(detail.intake)} />
        <Row label={sixClearLabel("problem.pain")} value={story.pain} />
        <Row label={t(MSG.volumeLabel)} value={[volume, hours].filter(Boolean).join(" · ")} />
        <Row label={needLabel("run_mode")} value={run} />
        <Row label={needLabel("recipient")} value={story.recipient} />
        <Row label={modePicLabel(mode)} value={story.pic_name} />
        <Row label={sixClearLabel("owner.teacher")} value={story.teacher_name} />
        <Row label={needLabel("go_live")} value={[story.go_live.date ? fmtDate(story.go_live.date) : "", story.go_live.why].filter(Boolean).join(" · ")} />
        <Row label={t(MSG.extra)} value={story.extra} />
      </dl>
    </section>
  );
}

const TAG_TONE = { u: "bg-accent/10 text-accent", a: "bg-status-info-bg text-status-info", n: "bg-card-2 text-muted", "": "bg-status-warn-bg text-status-warn" } as const;

function SixRoReadOnly({ fields }: { fields: SixRoField[] }) {
  const groups: { group: SixClearGroup; fields: SixRoField[] }[] = [];
  for (const f of fields) {
    const g = sixClearGroupOf(f.field_id);
    const last = groups.at(-1);
    if (last && last.group === g) last.fields.push(f);
    else groups.push({ group: g, fields: [f] });
  }
  return (
    <section aria-labelledby="wi-six" className={SECTION_CLS}>
      <h2 id="wi-six" className="text-sm font-semibold text-ink">{t(MSG.sixRo)}</h2>
      {groups.map(({ group, fields: items }) => (
        <div key={group} className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold text-ink">{sixClearGroupTitle(group)}</h3>
          <dl className="flex flex-col gap-2">
            {items.map((f) => {
              const tag = sixClearTag(f.state);
              return (
                <div key={f.field_id} data-field={f.field_id} className="flex flex-col gap-0.5 rounded-xl bg-card-2 px-3 py-2">
                  <dt className="flex flex-wrap items-center gap-2 text-xs font-medium text-muted">
                    {sixClearLabel(f.field_id)} <Badge className={TAG_TONE[tag.variant]}>{tag.label}</Badge>
                    {f.stale && <span className="text-status-warn">{t(MSG.stale)}</span>}
                  </dt>
                  <dd className="whitespace-pre-wrap break-words text-sm text-ink" data-i18n="user-content">{f.value || "—"}</dd>
                </div>
              );
            })}
          </dl>
        </div>
      ))}
    </section>
  );
}

/** Phần chỉ đọc chung của hai màn chi tiết. */
export function IntakeReadOnly({ detail }: { detail: WorkIntakeDetail }) {
  return (
    <div className="flex flex-col gap-4">
      <StorySummary detail={detail} />
      <IntakeAttachments intakeId={detail.intake.intake_id} files={detail.attachments} expired={detail.expired_attachments} />
      <SixRoReadOnly fields={detail.six_ro.fields} />
      <section aria-labelledby="wi-flow-title" className={SECTION_CLS}>
        <h2 id="wi-flow-title" className="text-sm font-semibold text-ink">{t(MSG.flow)}</h2>
        <IntakeFlowDiagram input={toModelInput(detail)} />
      </section>
      <DuplicateResult check={detail.duplicate_check} ack={detail.duplicate_ack} />
      <IntakeTimeline events={detail.events} />
    </div>
  );
}

/** Đầu phiếu; `children` = link phụ ở cuối hàng (vd "Phiếu của tôi" cho người gửi, D38). */
export function IntakeHeader({ intake, children }: { intake: WorkIntake; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <h1 className="text-2xl font-semibold text-ink">
        <span>{intake.code ?? t(MSG.noCode)}</span> · <span data-i18n="user-content">{intake.title}</span>
      </h1>
      <IntakeStatusBadge status={intake.status} />
      {children}
    </div>
  );
}

/** 403 ⇒ khung thiếu quyền chung; 404 ⇒ "không tìm thấy" (BE không lộ tồn tại); còn lại câu của server. */
export function IntakeLoadError({ error }: { error: unknown }) {
  if (error instanceof ApiError && error.status === 403) return <NoPermission />;
  if (error instanceof ApiError && error.status === 404) return <EmptyState title={t(MSG.notFound)} hint={t(MSG.notFoundHint)} />;
  return <ErrorNote message={formatApiError(error, t(MSG.loadError))} />;
}

export function useIntakeDetail(intakeId: string) {
  return useQuery({ queryKey: WORK_INTAKE_KEYS.detail(intakeId), queryFn: () => workIntakeApi.get(intakeId), retry: false });
}

function SubmitterActions({ intake, canWithdraw }: { intake: WorkIntake; canWithdraw: boolean }) {
  const id = useId();
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [reason, setReason] = useState("");
  const [reply, setReply] = useState("");
  const done = () => void queryClient.invalidateQueries({ queryKey: WORK_INTAKE_KEYS.all });
  const withdraw = useMutation({ mutationFn: () => workIntakeApi.withdraw(intake.intake_id, reason.trim() || undefined), onSuccess: done });
  const send = useMutation({ mutationFn: () => workIntakeApi.reply(intake.intake_id, reply.trim()), onSuccess: () => { setReply(""); done(); } });
  const error = withdraw.error ?? send.error;
  return (
    <section className="flex flex-col gap-3">
      {intake.status === "need_info" && (
        <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); if (reply.trim() && !send.isPending) send.mutate(); }}>
          <label htmlFor={`${id}-reply`} className="text-sm font-medium text-ink">{t(MSG.reply)}</label>
          <textarea id={`${id}-reply`} rows={3} value={reply} onChange={(e) => setReply(e.target.value)} className={INPUT_CLS} />
          <div><Button type="submit" disabled={!reply.trim() || send.isPending}>{t(MSG.send)}</Button></div>
          <p className="text-xs text-muted">
            {t(MSG.replyHint, { button: sixClearConfirmLabel() })}{" "}
            <Link to={`/work-intake/${encodeURIComponent(intake.intake_id)}/six-clear`} className="font-semibold text-accent hover:underline">
              {t(MSG.replyHintLink)}
            </Link>
          </p>
        </form>
      )}
      {canWithdraw && !confirming && (
        <div><Button type="button" variant="ghost" onClick={() => setConfirming(true)}>{t(MSG.withdraw)}</Button></div>
      )}
      {canWithdraw && confirming && (
        <div className="flex flex-col gap-2">
          <label htmlFor={`${id}-reason`} className="text-sm font-medium text-ink">{t(MSG.withdrawReason)}</label>
          <input id={`${id}-reason`} value={reason} onChange={(e) => setReason(e.target.value)} className={INPUT_CLS} />
          <div className="flex gap-2">
            <Button type="button" variant="danger" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>{t(MSG.withdrawConfirm)}</Button>
            <Button type="button" variant="ghost" onClick={() => setConfirming(false)}>{t(MSG.cancel)}</Button>
          </div>
        </div>
      )}
      {error && <ErrorNote message={formatApiError(error, t(MSG.actionError))} />}
    </section>
  );
}

export function IntakeDetail({ intakeId }: { intakeId: string }) {
  const detail = useIntakeDetail(intakeId);
  const settings = useWorkIntakeSettings();
  const { username } = useCapabilitySet();
  const intake = detail.data?.intake;
  const bridge = useTeachBridge(intake);
  if (detail.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (detail.isError || !detail.data || !intake) return <IntakeLoadError error={detail.error} />;
  const isSubmitter = Boolean(username) && username === intake.submitter_sub;
  const canWithdraw = isSubmitter && (settings.data?.transitions[intake.status] ?? []).includes("withdrawn");
  // Người gửi còn sửa phiếu: nháp / đang xác nhận, và khi team chuyển `need_info` (OQ-15; cùng tập với khung 3 bước).
  const editable = isSubmitter && SUBMITTER_EDITABLE.includes(intake.status);
  return (
    <div className="flex flex-col gap-4">
      <IntakeHeader intake={intake}>
        {/* D38: người gửi quay về danh sách phiếu của mình — nhãn đọc từ mục nav (một nguồn chữ). */}
        {isSubmitter && (
          <Link to={WORK_INTAKE_MINE_PATH} className="ml-auto text-sm font-semibold text-accent hover:underline">
            {navLabel(WORK_INTAKE_MINE_PATH)}
          </Link>
        )}
      </IntakeHeader>
      {editable && (
        <Link to={`/work-intake/${encodeURIComponent(intake.intake_id)}/story`} className="text-sm font-semibold text-accent hover:underline">
          {t(MSG.continueStory)}
        </Link>
      )}
      <TeachBridgeButton bridge={bridge} />
      {isSubmitter && <SubmitterActions intake={intake} canWithdraw={canWithdraw} />}
      <IntakeReadOnly detail={detail.data} />
    </div>
  );
}
