/**
 * Chi tiết phiếu ở màn Quản lý (spec work-intake T-19, `/work-intake/manage/:id`): cùng phần chỉ đọc với
 * `IntakeDetail` (`IntakeReadOnly`) + thao tác của team qua `PATCH /work-intake/{id}`: Duyệt + làn (làn duyệt từ
 * `settings.approve_lanes`, D37), Từ chối (tuỳ chọn làn "Không phù hợp"), Cần thêm thông tin, Đánh dấu trùng, và ô tài khoản
 * người phụ trách / người dạy / PIC (tài khoản gõ tay — Portal không có ô chọn người, RV2-2). Bước được phép lấy
 * từ `settings.transitions` của server (một nguồn); bước sai ⇒ 409 hiện câu của server. Người chỉ có
 * `work_intake.view_all` xem chỉ đọc (không nút thao tác, không ô nhắn).
 * Ô "Nhắn người gửi" (D39) chỉ gửi lời nhắn qua `POST /replies`, không đổi trạng thái. Nút "Bắt đầu dạy việc" qua `useTeachBridge`.
 */
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorNote, Spinner } from "@/components/ui";
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import { formatApiError } from "@/lib/teachErrors";
import { useCapabilitySet } from "@/lib/useCapability";
import { WORK_INTAKE_KEYS, workIntakeApi } from "@/lib/workIntakeApi";
import type { WorkIntake, WorkIntakeLane, WorkIntakePatch, WorkIntakeSettings, WorkIntakeStatus } from "@/lib/workIntakeTypes";
import { IntakeHeader, IntakeLoadError, IntakeReadOnly, useIntakeDetail } from "@/components/workIntake/IntakeDetail";
import { useTeachBridge } from "@/components/workIntake/useTeachBridge";
import {
  INPUT_CLS, laneLabel, SECTION_CLS, TeachBridgeButton, useWorkIntakeSettings,
} from "@/components/workIntake/workIntakePortal";

const MSG = defineMessages({
  loading: { id: "work.intake.manage.detail.loading", defaultMessage: "Đang tải phiếu…", description: "Spinner tải chi tiết phiếu ở màn quản lý" },
  actions: { id: "work.intake.manage.actions.heading", defaultMessage: "Xử lý phiếu", description: "Tiêu đề khối thao tác của team" },
  lane: { id: "work.intake.manage.actions.lane", defaultMessage: "Làn xử lý", description: "Nhãn ô chọn làn khi duyệt" },
  message: { id: "work.intake.manage.actions.message", defaultMessage: "Lời nhắn / lý do cho người gửi", description: "Nhãn ô lời nhắn; bắt buộc khi từ chối, cần thêm thông tin, đánh dấu trùng" },
  messageHint: { id: "work.intake.manage.actions.message-hint", defaultMessage: "Bắt buộc khi Từ chối, Cần thêm thông tin hoặc Đánh dấu trùng. Người gửi thấy lời nhắn trên dòng thời gian.", description: "Gợi ý ô lời nhắn" },
  dupOf: { id: "work.intake.manage.actions.duplicate-of", defaultMessage: "Trùng với phiếu (mã hoặc id)", description: "Nhãn ô phiếu gốc khi đánh dấu trùng" },
  notFit: { id: "work.intake.manage.actions.not-fit", defaultMessage: "Ghi làn \"Không phù hợp\" khi từ chối", description: "Ô chọn: đặt lane not_fit cùng lúc từ chối" },
  approve: { id: "work.intake.manage.actions.approve", defaultMessage: "Duyệt", description: "Nút duyệt phiếu" },
  reject: { id: "work.intake.manage.actions.reject", defaultMessage: "Từ chối", description: "Nút từ chối phiếu" },
  needInfo: { id: "work.intake.manage.actions.need-info", defaultMessage: "Cần thêm thông tin", description: "Nút hỏi thêm người gửi" },
  markDup: { id: "work.intake.manage.actions.mark-duplicate", defaultMessage: "Đánh dấu trùng", description: "Nút đánh dấu phiếu trùng" },
  settingsError: { id: "work.intake.manage.settings-error", defaultMessage: "Chưa tải được các bước xử lý của phiếu — tải lại trang để thử lại.", description: "Lỗi tải /work-intake/settings ở màn quản lý (không biết bước nào được phép)" },
  noMove: { id: "work.intake.manage.actions.no-move", defaultMessage: "Trạng thái này không còn bước xử lý nào.", description: "Khi trạng thái hiện tại không có bước kế tiếp" },
  people: { id: "work.intake.manage.people.heading", defaultMessage: "Người liên quan (tài khoản)", description: "Tiêu đề khối ô tài khoản" },
  peopleHint: { id: "work.intake.manage.people.hint", defaultMessage: "Nhập tên đăng nhập. Người dạy và người quyết định cùng đơn vị với phiếu sẽ xem được phiếu; người dạy bắt đầu được dạy việc.", description: "Gợi ý khối ô tài khoản" },
  assignee: { id: "work.intake.manage.people.assignee", defaultMessage: "Người phụ trách (team AI)", description: "Nhãn ô tài khoản người phụ trách" },
  teacher: { id: "work.intake.manage.people.teacher", defaultMessage: "Người dạy", description: "Nhãn ô tài khoản người dạy (teacher_sub)" },
  pic: { id: "work.intake.manage.people.pic", defaultMessage: "Người quyết định", description: "Nhãn ô tài khoản PIC (pic_sub)" },
  replyHeading: { id: "work.intake.manage.reply.heading", defaultMessage: "Nhắn người gửi", description: "Tiêu đề khối chỉ gửi lời nhắn (D39: không đổi trạng thái phiếu)" },
  replyLabel: { id: "work.intake.manage.reply.label", defaultMessage: "Lời nhắn", description: "Nhãn ô lời nhắn chỉ-trả-lời của team" },
  replyHint: { id: "work.intake.manage.reply.hint", defaultMessage: "Chỉ gửi lời nhắn lên dòng thời gian của phiếu, trạng thái phiếu không đổi.", description: "Gợi ý khối chỉ gửi lời nhắn (D39/D29)" },
  replySend: { id: "work.intake.manage.reply.send", defaultMessage: "Gửi lời nhắn", description: "Nút gửi lời nhắn không đổi trạng thái" },
  replySent: { id: "work.intake.manage.reply.sent", defaultMessage: "Đã gửi lời nhắn.", description: "Thông báo gửi lời nhắn thành công" },
  savePeople: { id: "work.intake.manage.people.save", defaultMessage: "Lưu người liên quan", description: "Nút lưu ô tài khoản" },
  saved: { id: "work.intake.manage.saved", defaultMessage: "Đã cập nhật phiếu.", description: "Thông báo cập nhật thành công" },
  error: { id: "work.intake.manage.error", defaultMessage: "Không cập nhật được — vui lòng thử lại.", description: "Lỗi chung khi cập nhật phiếu" },
});

type PeopleKey = "assignee_sub" | "teacher_sub" | "pic_sub";
const PEOPLE: { key: PeopleKey; label: MessageDescriptor }[] = [
  { key: "assignee_sub", label: MSG.assignee }, { key: "teacher_sub", label: MSG.teacher }, { key: "pic_sub", label: MSG.pic },
];

/** Chỉ ô tài khoản đã đổi (rỗng ⇒ `null` = xoá). */
export function buildPeoplePatch(intake: WorkIntake, next: Record<PeopleKey, string>): WorkIntakePatch {
  const patch: WorkIntakePatch = {};
  for (const { key } of PEOPLE) {
    const v = next[key].trim();
    if (v !== (intake[key] ?? "")) patch[key] = v || null;
  }
  return patch;
}

function usePatch(intakeId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: WorkIntakePatch) => workIntakeApi.patch(intakeId, body),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: WORK_INTAKE_KEYS.all }),
  });
}

type Save = ReturnType<typeof usePatch>;
const TEAM_MOVES: readonly WorkIntakeStatus[] = ["approved", "rejected", "need_info", "duplicate"];

function TeamActions({ intake, settings, save }: { intake: WorkIntake; settings: WorkIntakeSettings | undefined; save: Save }) {
  const id = useId();
  // Chỉ các bước team bấm ở đây (in_build/live đi qua cầu nối / PATCH riêng); thứ tự và quyền do server quyết.
  const moves = (settings?.transitions[intake.status] ?? []).filter((s) => TEAM_MOVES.includes(s));
  // D37: ô làn khi duyệt chỉ liệt kê `approve_lanes` của server (một nguồn, `work_intake.APPROVE_LANES`).
  const lanes = settings?.approve_lanes ?? [];
  const [lane, setLane] = useState<WorkIntakeLane | "">(intake.lane ?? "");
  const [message, setMessage] = useState("");
  const [dupOf, setDupOf] = useState("");
  const [notFit, setNotFit] = useState(false);
  const reply = message.trim();
  const busy = save.isPending;
  const send = (body: WorkIntakePatch) => save.mutate(body, { onSuccess: () => setMessage("") });
  return (
    <section aria-labelledby={`${id}-h`} className={SECTION_CLS}>
      <h2 id={`${id}-h`} className="text-sm font-semibold text-ink">{t(MSG.actions)}</h2>
      {settings && moves.length === 0 && <p className="text-sm text-muted">{t(MSG.noMove)}</p>}
      {moves.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <label htmlFor={`${id}-msg`} className="text-xs font-medium text-ink">{t(MSG.message)}</label>
          <textarea id={`${id}-msg`} rows={2} value={message} onChange={(e) => setMessage(e.target.value)} className={INPUT_CLS} aria-describedby={`${id}-hint`} />
          <p id={`${id}-hint`} className="text-xs text-muted">{t(MSG.messageHint)}</p>
        </div>
      )}
      {moves.includes("approved") && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-lane`} className="text-xs font-medium text-ink">{t(MSG.lane)}</label>
            <select id={`${id}-lane`} className={INPUT_CLS} value={lane} onChange={(e) => setLane(e.target.value as WorkIntakeLane | "")}>
              <option value="">—</option>
              {lanes.map((l) => <option key={l} value={l}>{laneLabel(l)}</option>)}
            </select>
          </div>
          <Button type="button" disabled={busy || !lane} onClick={() => lane && send({ status: "approved", lane, ...(reply ? { reply } : {}) })}>
            {t(MSG.approve)}
          </Button>
        </div>
      )}
      <div className="flex flex-wrap items-end gap-2">
        {moves.includes("rejected") && (
          <>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input type="checkbox" checked={notFit} onChange={(e) => setNotFit(e.target.checked)} /> {t(MSG.notFit)}
            </label>
            <Button type="button" variant="danger" disabled={busy || !reply} onClick={() => send({ status: "rejected", reply, ...(notFit ? { lane: "not_fit" } : {}) })}>
              {t(MSG.reject)}
            </Button>
          </>
        )}
        {moves.includes("need_info") && (
          <Button type="button" variant="ghost" disabled={busy || !reply} onClick={() => send({ status: "need_info", reply })}>{t(MSG.needInfo)}</Button>
        )}
      </div>
      {moves.includes("duplicate") && (
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex flex-col gap-1">
            <label htmlFor={`${id}-dup`} className="text-xs font-medium text-ink">{t(MSG.dupOf)}</label>
            <input id={`${id}-dup`} value={dupOf} onChange={(e) => setDupOf(e.target.value)} className={INPUT_CLS} />
          </div>
          <Button type="button" variant="ghost" disabled={busy || !reply || !dupOf.trim()} onClick={() => send({ status: "duplicate", duplicate_of: dupOf.trim(), reply })}>
            {t(MSG.markDup)}
          </Button>
        </div>
      )}
    </section>
  );
}

/** D39: team chỉ nhắn (`POST /replies`, không PATCH, không đổi trạng thái — D29); BE là cổng thật (409 trước khi gửi). */
function ReplyForm({ intakeId }: { intakeId: string }) {
  const id = useId();
  const queryClient = useQueryClient();
  const [body, setBody] = useState("");
  const send = useMutation({
    mutationFn: (text: string) => workIntakeApi.reply(intakeId, text),
    onSuccess: () => { setBody(""); void queryClient.invalidateQueries({ queryKey: WORK_INTAKE_KEYS.all }); },
  });
  const text = body.trim();
  return (
    <form
      aria-labelledby={`${id}-h`} className={SECTION_CLS}
      onSubmit={(e) => { e.preventDefault(); if (text && !send.isPending) send.mutate(text); }}
    >
      <h2 id={`${id}-h`} className="text-sm font-semibold text-ink">{t(MSG.replyHeading)}</h2>
      <label htmlFor={`${id}-body`} className="text-xs font-medium text-ink">{t(MSG.replyLabel)}</label>
      <textarea id={`${id}-body`} rows={2} value={body} onChange={(e) => setBody(e.target.value)} className={INPUT_CLS} aria-describedby={`${id}-hint`} />
      <p id={`${id}-hint`} className="text-xs text-muted">{t(MSG.replyHint)}</p>
      <div><Button type="submit" variant="ghost" disabled={!text || send.isPending}>{t(MSG.replySend)}</Button></div>
      {send.isError && <ErrorNote message={formatApiError(send.error, t(MSG.error))} />}
      {send.isSuccess && <p className="text-sm text-status-ok" role="status">{t(MSG.replySent)}</p>}
    </form>
  );
}

function PeopleForm({ intake, save }: { intake: WorkIntake; save: Save }) {
  const id = useId();
  const [people, setPeople] = useState<Record<PeopleKey, string>>({
    assignee_sub: intake.assignee_sub ?? "", teacher_sub: intake.teacher_sub ?? "", pic_sub: intake.pic_sub ?? "",
  });
  const patch = buildPeoplePatch(intake, people);
  const empty = Object.keys(patch).length === 0;
  return (
    <form
      aria-labelledby={`${id}-h`} className={SECTION_CLS}
      onSubmit={(e) => { e.preventDefault(); if (!empty && !save.isPending) save.mutate(patch); }}
    >
      <h2 id={`${id}-h`} className="text-sm font-semibold text-ink">{t(MSG.people)}</h2>
      <p className="text-xs text-muted">{t(MSG.peopleHint)}</p>
      <div className="flex flex-wrap items-end gap-3">
        {PEOPLE.map(({ key, label }) => (
          <div key={key} className="flex flex-col gap-1">
            <label htmlFor={`${id}-${key}`} className="text-xs font-medium text-ink">{t(label)}</label>
            <input
              id={`${id}-${key}`} value={people[key]} autoComplete="off" className={INPUT_CLS}
              onChange={(e) => setPeople({ ...people, [key]: e.target.value })}
            />
          </div>
        ))}
        <Button type="submit" variant="ghost" disabled={empty || save.isPending}>{t(MSG.savePeople)}</Button>
      </div>
    </form>
  );
}

export function ManageDetail({ intakeId }: { intakeId: string }) {
  const detail = useIntakeDetail(intakeId);
  const settings = useWorkIntakeSettings();
  const { can } = useCapabilitySet();
  const intake = detail.data?.intake;
  const bridge = useTeachBridge(intake);
  const save = usePatch(intakeId);
  if (detail.isLoading) return <Spinner label={t(MSG.loading)} />;
  if (detail.isError || !detail.data || !intake) return <IntakeLoadError error={detail.error} />;
  // Chỉ `view_all` (đã biết không có `manage`) ⇒ chỉ đọc; chưa biết quyền ⇒ hiện, backend là cổng thật.
  const canManage = can("work_intake.manage");
  return (
    <div className="flex flex-col gap-4">
      <IntakeHeader intake={intake} />
      <TeachBridgeButton bridge={bridge} />
      {canManage && (
        <>
          {settings.isError
            ? <ErrorNote message={formatApiError(settings.error, t(MSG.settingsError))} />
            : <TeamActions key={`${intake.status}:${intake.revision}`} intake={intake} settings={settings.data} save={save} />}
          <ReplyForm intakeId={intake.intake_id} />
          <PeopleForm key={`people:${intake.revision}`} intake={intake} save={save} />
          {save.isError && <ErrorNote message={formatApiError(save.error, t(MSG.error))} />}
          {save.isSuccess && <p className="text-sm text-status-ok" role="status">{t(MSG.saved)}</p>}
        </>
      )}
      <IntakeReadOnly detail={detail.data} />
    </div>
  );
}
