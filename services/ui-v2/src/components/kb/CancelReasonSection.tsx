/**
 * Mã lý do huỷ FAQ (D-7, R-7). Mã dùng chung chỉ đọc (PATCH ⇒ 409 `ROW_IS_SHARED`):
 * "Tạo bản riêng" = POST cùng mã cho đơn vị (tắt một mã dùng chung = bản riêng ở trạng
 * thái lưu trữ). `counts_for_ai=false` loại mã khỏi M1–M6, M8 (vẫn có trong M7).
 *
 * R-48: không có `kb.config` ⇒ ghi chú "chỉ đọc" + biểu mẫu "Thêm mã lý do" và nút trên từng
 * hàng vẫn hiện nhưng bị khoá — không có đường gửi (server vẫn 403).
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { kbLifecycleApi } from "@/lib/kbLifecycleApi";
import type { KbCancelReason, KbConfigRowStatus } from "@/lib/kbLifecycleTypes";
import { Button, Spinner } from "@/components/ui";
import {
  ConfigReadOnlyNote, ConfigSection, configErrorMessage, RefusedNote, SavedNote, useCanConfigure,
  useSavedNote,
} from "@/components/kb/LifecycleConfigShared";
import {
  CancelReasonForm, type CancelReasonDraft, type CancelReasonMode,
} from "@/components/kb/CancelReasonForm";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  yes: { id: "kb.cancel-reason-section.yes", defaultMessage: "Có", description: "Giá trị có" },
  saved: { id: "kb.cancel-reason-section.saved", defaultMessage: "Đã lưu mã {code}.", description: "Thông báo lưu mã; {code} = mã" },
  saveError: { id: "kb.cancel-reason-section.save-error", defaultMessage: "Không lưu được mã lý do.", description: "Lỗi lưu mã" },
  reactivated: { id: "kb.cancel-reason-section.reactivated", defaultMessage: "Đã dùng lại mã {code}.", description: "Thông báo dùng lại mã" },
  archived: { id: "kb.cancel-reason-section.archived", defaultMessage: "Đã lưu trữ mã {code}.", description: "Thông báo lưu trữ mã" },
  updateError: { id: "kb.cancel-reason-section.update-error", defaultMessage: "Không cập nhật được mã.", description: "Lỗi cập nhật mã" },
  title: { id: "kb.cancel-reason-section.title", defaultMessage: "Mã lý do huỷ FAQ", description: "Tiêu đề mục cấu hình" },
  desc: { id: "kb.cancel-reason-section.desc", defaultMessage: "Người huỷ FAQ phải chọn một mã. Mã dùng chung chỉ đọc — bấm “Tạo bản riêng” để đổi nhãn hoặc tắt cho pháp nhân của bạn. Mã {code} luôn hoạt động và bắt buộc ghi chú.", description: "Mô tả mục; {code} = mã luôn hoạt động" },
  what: { id: "kb.cancel-reason-section.what", defaultMessage: "mã lý do huỷ", description: "Tên dữ liệu trong câu từ chối (chèn vào câu)" },
  add: { id: "kb.cancel-reason-section.add", defaultMessage: "Thêm mã lý do", description: "Nút thêm mã" },
  caption: { id: "kb.cancel-reason-section.caption", defaultMessage: "Mã lý do huỷ FAQ", description: "Caption bảng" },
  colCode: { id: "kb.cancel-reason-section.col-code", defaultMessage: "Mã", description: "Tiêu đề cột bảng mã lý do" },
  colLabel: { id: "kb.cancel-reason-section.col-label", defaultMessage: "Nhãn", description: "Tiêu đề cột bảng mã lý do" },
  colAi: { id: "kb.cancel-reason-section.col-ai", defaultMessage: "Tính vào AI", description: "Tiêu đề cột bảng mã lý do" },
  colOcr: { id: "kb.cancel-reason-section.col-ocr", defaultMessage: "Chỉ OCR", description: "Tiêu đề cột bảng mã lý do" },
  colNote: { id: "kb.cancel-reason-section.col-note", defaultMessage: "Bắt buộc ghi chú", description: "Tiêu đề cột bảng mã lý do" },
  colOrd: { id: "kb.cancel-reason-section.col-ord", defaultMessage: "Thứ tự", description: "Tiêu đề cột bảng mã lý do" },
  colStatus: { id: "kb.cancel-reason-section.col-status", defaultMessage: "Trạng thái", description: "Tiêu đề cột bảng mã lý do" },
  colActions: { id: "kb.cancel-reason-section.col-actions", defaultMessage: "Thao tác", description: "Tiêu đề cột bảng mã lý do" },
  active: { id: "kb.cancel-reason-section.active", defaultMessage: "Đang dùng", description: "Trạng thái mã" },
  archivedState: { id: "kb.cancel-reason-section.archived-state", defaultMessage: "Đã lưu trữ", description: "Trạng thái mã" },
  shared: { id: "kb.cancel-reason-section.shared", defaultMessage: "Dùng chung", description: "Nhãn mã dùng chung" },
  hasOwn: { id: "kb.cancel-reason-section.has-own", defaultMessage: " (đã có bản riêng)", description: "Hậu tố mã đã có bản riêng (giữ dấu cách đầu)" },
  overrideAria: { id: "kb.cancel-reason-section.override-aria", defaultMessage: "Tạo bản riêng của mã {code}", description: "aria-label" },
  override: { id: "kb.cancel-reason-section.override", defaultMessage: "Tạo bản riêng", description: "Nút tạo bản riêng" },
  editAria: { id: "kb.cancel-reason-section.edit-aria", defaultMessage: "Sửa mã {code}", description: "aria-label" },
  edit: { id: "kb.cancel-reason-section.edit", defaultMessage: "Sửa", description: "Nút sửa" },
  archiveAria: { id: "kb.cancel-reason-section.archive-aria", defaultMessage: "Lưu trữ mã {code}", description: "aria-label" },
  reuseAria: { id: "kb.cancel-reason-section.reuse-aria", defaultMessage: "Dùng lại mã {code}", description: "aria-label" },
  archive: { id: "kb.cancel-reason-section.archive", defaultMessage: "Lưu trữ", description: "Nút lưu trữ" },
  reuse: { id: "kb.cancel-reason-section.reuse", defaultMessage: "Dùng lại", description: "Nút dùng lại" },
});

const QK = ["kb", "lifecycle-config", "cancel-reasons"] as const;

const yes = (b: boolean) => (b ? t(MSG.yes) : "—");

export function CancelReasonSection() {
  const ids = useId();
  const qc = useQueryClient();
  const [mode, setMode] = useState<CancelReasonMode | null>(null);
  const [serverError, setServerError] = useState("");
  const [rowError, setRowError] = useState<{ id: number; msg: string } | null>(null);
  const [saved, setSaved, clearSaved] = useSavedNote();
  const canConfigure = useCanConfigure();
  const locked = !canConfigure;
  const open = (m: CancelReasonMode) => { if (!locked) setMode(m); };

  const list = useQuery({ queryKey: QK, queryFn: () => kbLifecycleApi.listCancelReasons(true), retry: false });
  const alwaysActive = list.data?.always_active ?? "KHAC";

  const save = useMutation({
    mutationFn: ({ m, d }: { m: CancelReasonMode; d: CancelReasonDraft }) => {
      const body = {
        label: d.label.trim(), counts_for_ai: d.counts_for_ai, ocr_only: d.ocr_only,
        requires_note: d.requires_note, ...(d.ord.trim() ? { ord: Number(d.ord) } : {}),
      };
      return m.kind === "edit"
        ? kbLifecycleApi.patchCancelReason(m.row.id, body)
        : kbLifecycleApi.upsertCancelReason({ code: d.code.trim(), ...body });
    },
    onMutate: () => setServerError(""),
    onSuccess: (row) => { setSaved(t(MSG.saved, { code: row.code })); setMode(null); },
    onError: (err) => setServerError(configErrorMessage(err, t(MSG.saveError))),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const status = useMutation({
    mutationFn: ({ row, next }: { row: KbCancelReason; next: KbConfigRowStatus }) =>
      kbLifecycleApi.patchCancelReason(row.id, { status: next }),
    onMutate: () => setRowError(null),
    onSuccess: (row) => setSaved(t(row.status === "active" ? MSG.reactivated : MSG.archived, { code: row.code })),
    onError: (err, v) => setRowError({ id: v.row.id, msg: configErrorMessage(err, t(MSG.updateError)) }),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const rows = list.data?.reasons ?? [];
  const ownCodes = new Set(rows.filter((r) => !r.shared).map((r) => r.code));

  return (
    <ConfigSection
      id={`${ids}-title`} title={t(MSG.title)}
      desc={t(MSG.desc, { code: alwaysActive })}
    >
      {list.isError && <RefusedNote err={list.error} what={t(MSG.what)} />}
      {list.isLoading && <Spinner />}
      {list.data && locked && <ConfigReadOnlyNote />}
      {list.data && locked && (
        <CancelReasonForm
          mode={{ kind: "new" }} alwaysActive={alwaysActive} pending={false} serverError="" locked
          onSubmit={() => undefined} onCancel={() => undefined}
        />
      )}
      {list.data && canConfigure && !mode && (
        <div><Button variant="ghost" onClick={() => open({ kind: "new" })}>{t(MSG.add)}</Button></div>
      )}
      {mode && canConfigure && (
        <CancelReasonForm
          key={mode.kind === "new" ? "new" : mode.kind === "edit" ? `e${mode.row.id}` : `o${mode.from.id}`}
          mode={mode} alwaysActive={alwaysActive} pending={save.isPending} serverError={serverError}
          onSubmit={(d) => save.mutate({ m: mode, d })}
          onCancel={() => { setMode(null); setServerError(""); }}
        />
      )}
      <SavedNote message={saved} onDone={clearSaved} />
      {rows.length > 0 && (
        <div className="scrollbar-ui overflow-x-auto">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <caption className="sr-only">{t(MSG.caption)}</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {[MSG.colCode, MSG.colLabel, MSG.colAi, MSG.colOcr, MSG.colNote, MSG.colOrd, MSG.colStatus, MSG.colActions].map((h) => (
                  <th key={h.id} scope="col" className="px-3 py-2">{t(h)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-line align-top">
                  <td className="px-3 py-2 font-medium text-ink">{r.code}</td>
                  <td className="px-3 py-2 text-ink">{r.label}</td>
                  <td className="px-3 py-2">{yes(r.counts_for_ai)}</td>
                  <td className="px-3 py-2">{yes(r.ocr_only)}</td>
                  <td className="px-3 py-2">{yes(r.requires_note)}</td>
                  <td className="px-3 py-2 text-muted">{r.ord}</td>
                  <td className="px-3 py-2 text-muted">
                    {r.status === "active" ? t(MSG.active) : t(MSG.archivedState)}
                    {r.shared && <span className="block text-xs">{t(MSG.shared)}{ownCodes.has(r.code) ? t(MSG.hasOwn) : ""}</span>}
                  </td>
                  <td className="px-3 py-2">
                    {r.shared ? (
                      <Button
                        variant="ghost" className="px-2 py-1 text-xs" disabled={locked || ownCodes.has(r.code)}
                        onClick={() => open({ kind: "override", from: r })}
                        aria-label={t(MSG.overrideAria, { code: r.code })}
                      >
                        {t(MSG.override)}
                      </Button>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        <Button
                          variant="ghost" className="px-2 py-1 text-xs" disabled={locked}
                          onClick={() => open({ kind: "edit", row: r })} aria-label={t(MSG.editAria, { code: r.code })}
                        >
                          {t(MSG.edit)}
                        </Button>
                        {r.code !== alwaysActive && (
                          <Button
                            variant="ghost" className="px-2 py-1 text-xs" disabled={locked || status.isPending}
                            onClick={() => {
                              if (!locked) status.mutate({ row: r, next: r.status === "active" ? "archived" : "active" });
                            }}
                            aria-label={t(r.status === "active" ? MSG.archiveAria : MSG.reuseAria, { code: r.code })}
                          >
                            {r.status === "active" ? t(MSG.archive) : t(MSG.reuse)}
                          </Button>
                        )}
                      </div>
                    )}
                    {rowError?.id === r.id && <p className="mt-1 text-xs text-status-err" role="alert">{rowError.msg}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </ConfigSection>
  );
}
