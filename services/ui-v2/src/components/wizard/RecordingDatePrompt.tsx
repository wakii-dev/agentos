import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import type { RecordingParam } from "@/lib/types";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  checking: { id: "teach.recording-date-prompt.checking", defaultMessage: "Đang kiểm tra bản ghi…", description: "Tiêu đề hộp thoại khi đang dò tham số ngày" },
  searching: { id: "teach.recording-date-prompt.searching", defaultMessage: "Đang tìm tham số ngày trong thao tác vừa ghi…", description: "Đang dò ô ngày trong thao tác vừa ghi" },
  title: { id: "teach.recording-date-prompt.title", defaultMessage: "Bản ghi có nhập ngày", description: "Tiêu đề hộp thoại: thao tác đã ghi có ô ngày" },
  keepFixed: { id: "teach.recording-date-prompt.keep-fixed", defaultMessage: "Giữ cố định", description: "Nút giữ nguyên ngày đã ghi" },
  saving: { id: "teach.recording-date-prompt.saving", defaultMessage: "Đang lưu…", description: "Nút lưu đang bận" },
  save: { id: "teach.recording-date-prompt.save", defaultMessage: "Lưu", description: "Nút lưu cấu hình ngày" },
  intro: { id: "teach.recording-date-prompt.intro", defaultMessage: "Nhân viên số thấy bạn nhập ngày khi thao tác. Bạn muốn <b>truyền ngày động</b> để mỗi ca làm tự đúng kỳ, hay giữ đúng ngày đã ghi?", description: "Giải thích lựa chọn ngày động; <b> = nhấn mạnh" },
  recorded: { id: "teach.recording-date-prompt.recorded", defaultMessage: "đã ghi: {value}", description: "Giá trị ngày đã ghi; {value} = giá trị" },
  modeAria: { id: "teach.recording-date-prompt.mode-aria", defaultMessage: "Cách nhập {param}", description: "aria-label ô chọn cách nhập tham số ngày" },
  modeRuntime: { id: "teach.recording-date-prompt.mode-runtime", defaultMessage: "User nhập mỗi ca làm", description: "Người dùng nhập ngày mỗi ca làm" },
  modeRelative: { id: "teach.recording-date-prompt.mode-relative", defaultMessage: "Lịch sẵn (tự động theo kỳ)", description: "Ngày tương đối tự động theo kỳ" },
  modeKeep: { id: "teach.recording-date-prompt.mode-keep", defaultMessage: "Giữ cố định ({value})", description: "Giữ ngày cố định; {value} = ngày đã ghi" },
  recordedDate: { id: "teach.recording-date-prompt.recorded-date", defaultMessage: "ngày đã ghi", description: "Thay cho giá trị ngày khi trống" },
  relativeAria: { id: "teach.recording-date-prompt.relative-aria", defaultMessage: "Mốc tương đối {param}", description: "aria-label ô chọn mốc ngày tương đối" },
  saveError: { id: "teach.recording-date-prompt.save-error", defaultMessage: "Không lưu được cấu hình ngày. Thử lại.", description: "Lỗi lưu cấu hình ngày" },
});

const RELATIVE_OPTS = ["today", "d-1", "mtd", "wtd", "last_month"] as const;

type Choice = { mode: "runtime" | "relative" | "keep"; relative?: string };

/**
 * Sau khi ghi xong (hoặc dạy lại): chạy smart-detection; nếu bản ghi có ô NGÀY thì hỏi
 * user muốn truyền ngày động không — "Lịch sẵn" (tương đối d-1/mtd…) hay "User nhập mỗi
 * ca làm" (runtime), hay giữ cố định. Áp dụng = templatize step (literal → {{runtime.X}})
 * qua PUT recorded_steps + lưu mode qua setRecordingParams (C7). Không có ngày → tự đóng.
 */
export function RecordingDatePrompt({
  sessionId,
  sourceKey,
  recordingId,
  onDone,
}: {
  sessionId: string;
  sourceKey: string;
  recordingId: string;
  onDone: () => void;
}) {
  const detect = useQuery({
    queryKey: ["rec-detect", sourceKey, recordingId],
    queryFn: () => api.recordingDetect(sourceKey, recordingId),
  });

  const dateSug = (detect.data?.suggestions ?? []).filter((s) => s.reason === "date_field");
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const choiceOf = (param: string): Choice => choices[param] ?? { mode: "runtime" };

  // Không có ô ngày → không cần hỏi. detect lỗi (vd BE wrapper chưa lên) → đóng êm,
  // không chặn luồng (dạy ngày động sẽ có khi BE sẵn sàng).
  useEffect(() => {
    if (detect.isError) onDone();
    else if (detect.isSuccess && dateSug.length === 0) onDone();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detect.isSuccess, detect.isError, dateSug.length]);

  const apply = useMutation({
    mutationFn: async () => {
      const steps = detect.data?.steps ?? [];
      const newSteps = steps.map((st) => ({ ...st }));
      const params: RecordingParam[] = [];
      let changed = false;
      for (const s of dateSug) {
        const c = choiceOf(s.param);
        if (c.mode === "keep") continue;
        const idx = newSteps.findIndex((x) => x.seq === s.seq);
        if (idx >= 0) {
          newSteps[idx] = { ...newSteps[idx], value: s.suggested };
          changed = true;
        }
        params.push(
          c.mode === "relative"
            ? { key: s.param, mode: "relative", relative: c.relative ?? "mtd" }
            : { key: s.param, mode: "runtime" },
        );
      }
      if (changed) await api.recordingUpdateSteps(sourceKey, recordingId, newSteps);
      if (params.length) await api.setRecordingParams(sessionId, recordingId, params);
    },
    onSuccess: onDone,
  });

  // Chưa xong detect (hoặc không có ngày → useEffect đã đóng): hiện spinner nhẹ.
  if (!detect.isSuccess || dateSug.length === 0) {
    return (
      <Modal open title={t(MSG.checking)} onClose={onDone}>
        <Spinner label={t(MSG.searching)} />
      </Modal>
    );
  }

  return (
    <Modal
      open
      title={t(MSG.title)}
      onClose={onDone}
      footer={
        <>
          <Button variant="ghost" onClick={onDone} disabled={apply.isPending}>{t(MSG.keepFixed)}</Button>
          <Button onClick={() => apply.mutate()} disabled={apply.isPending}>
            {apply.isPending ? t(MSG.saving) : t(MSG.save)}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-sm text-muted">
        {tNode(MSG.intro, { b: (chunks) => <b>{chunks}</b> })}
      </p>
      <div className="flex flex-col gap-3">
        {dateSug.map((s) => {
          const c = choiceOf(s.param);
          return (
            <div key={s.param} className="rounded-xl border border-line bg-card-2 p-3">
              <div className="mb-2 flex items-center gap-2 text-sm">
                <code className="rounded bg-card px-1.5 py-0.5 text-xs text-ink">{s.param}</code>
                <span className="text-muted" data-i18n="user-content">{t(MSG.recorded, { value: s.current || "—" })}</span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label={t(MSG.modeAria, { param: s.param })}
                  value={c.mode}
                  onChange={(e) => setChoices((m) => ({ ...m, [s.param]: { ...c, mode: e.target.value as Choice["mode"] } }))}
                  className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                >
                  <option value="runtime">{t(MSG.modeRuntime)}</option>
                  <option value="relative">{t(MSG.modeRelative)}</option>
                  <option value="keep">{t(MSG.modeKeep, { value: s.current || t(MSG.recordedDate) })}</option>
                </select>
                {c.mode === "relative" && (
                  <select
                    aria-label={t(MSG.relativeAria, { param: s.param })}
                    value={c.relative ?? "mtd"}
                    onChange={(e) => setChoices((m) => ({ ...m, [s.param]: { mode: "relative", relative: e.target.value } }))}
                    className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                  >
                    {RELATIVE_OPTS.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                )}
              </div>
            </div>
          );
        })}
      </div>
      {apply.isError && (
        <p className="mt-3 text-sm text-status-err">{t(MSG.saveError)}</p>
      )}
    </Modal>
  );
}
