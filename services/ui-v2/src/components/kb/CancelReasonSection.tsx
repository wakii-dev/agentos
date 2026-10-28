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

const QK = ["kb", "lifecycle-config", "cancel-reasons"] as const;

const yes = (b: boolean) => (b ? "Có" : "—");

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
    onSuccess: (row) => { setSaved(`Đã lưu mã ${row.code}.`); setMode(null); },
    onError: (err) => setServerError(configErrorMessage(err, "Không lưu được mã lý do.")),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const status = useMutation({
    mutationFn: ({ row, next }: { row: KbCancelReason; next: KbConfigRowStatus }) =>
      kbLifecycleApi.patchCancelReason(row.id, { status: next }),
    onMutate: () => setRowError(null),
    onSuccess: (row) => setSaved(`Đã ${row.status === "active" ? "dùng lại" : "lưu trữ"} mã ${row.code}.`),
    onError: (err, v) => setRowError({ id: v.row.id, msg: configErrorMessage(err, "Không cập nhật được mã.") }),
    onSettled: () => qc.invalidateQueries({ queryKey: QK }),
  });

  const rows = list.data?.reasons ?? [];
  const ownCodes = new Set(rows.filter((r) => !r.shared).map((r) => r.code));

  return (
    <ConfigSection
      id={`${ids}-title`} title="Mã lý do huỷ FAQ"
      desc={`Người huỷ FAQ phải chọn một mã. Mã dùng chung chỉ đọc — bấm “Tạo bản riêng” để đổi nhãn hoặc tắt cho đơn vị. Mã ${alwaysActive} luôn hoạt động và bắt buộc ghi chú.`}
    >
      {list.isError && <RefusedNote err={list.error} what="mã lý do huỷ" />}
      {list.isLoading && <Spinner />}
      {list.data && locked && <ConfigReadOnlyNote />}
      {list.data && locked && (
        <CancelReasonForm
          mode={{ kind: "new" }} alwaysActive={alwaysActive} pending={false} serverError="" locked
          onSubmit={() => undefined} onCancel={() => undefined}
        />
      )}
      {list.data && canConfigure && !mode && (
        <div><Button variant="ghost" onClick={() => open({ kind: "new" })}>Thêm mã lý do</Button></div>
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
        <div className="overflow-x-auto">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <caption className="sr-only">Mã lý do huỷ FAQ</caption>
            <thead className="bg-card-2 text-xs uppercase text-muted">
              <tr>
                {["Mã", "Nhãn", "Tính vào AI", "Chỉ OCR", "Bắt buộc ghi chú", "Thứ tự", "Trạng thái", "Thao tác"].map((h) => (
                  <th key={h} scope="col" className="px-3 py-2">{h}</th>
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
                    {r.status === "active" ? "Đang dùng" : "Đã lưu trữ"}
                    {r.shared && <span className="block text-xs">Dùng chung{ownCodes.has(r.code) ? " (đã có bản riêng)" : ""}</span>}
                  </td>
                  <td className="px-3 py-2">
                    {r.shared ? (
                      <Button
                        variant="ghost" className="px-2 py-1 text-xs" disabled={locked || ownCodes.has(r.code)}
                        onClick={() => open({ kind: "override", from: r })}
                        aria-label={`Tạo bản riêng của mã ${r.code}`}
                      >
                        Tạo bản riêng
                      </Button>
                    ) : (
                      <div className="flex flex-wrap gap-1">
                        <Button
                          variant="ghost" className="px-2 py-1 text-xs" disabled={locked}
                          onClick={() => open({ kind: "edit", row: r })} aria-label={`Sửa mã ${r.code}`}
                        >
                          Sửa
                        </Button>
                        {r.code !== alwaysActive && (
                          <Button
                            variant="ghost" className="px-2 py-1 text-xs" disabled={locked || status.isPending}
                            onClick={() => {
                              if (!locked) status.mutate({ row: r, next: r.status === "active" ? "archived" : "active" });
                            }}
                            aria-label={`${r.status === "active" ? "Lưu trữ" : "Dùng lại"} mã ${r.code}`}
                          >
                            {r.status === "active" ? "Lưu trữ" : "Dùng lại"}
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
