import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, Spinner } from "@/components/ui";
import { Modal } from "@/components/sessions/Modal";
import type { RecordingParam } from "@/lib/types";

const RELATIVE_OPTS = ["today", "d-1", "mtd", "wtd", "last_month"] as const;

type Choice = { mode: "runtime" | "relative" | "keep"; relative?: string };

/**
 * Sau khi ghi xong (hoặc dạy lại): chạy smart-detection; nếu bản ghi có ô NGÀY thì hỏi
 * user muốn truyền ngày động không — "Lịch sẵn" (tương đối d-1/mtd…) hay "User nhập mỗi
 * lần chạy" (runtime), hay giữ cố định. Áp dụng = templatize step (literal → {{runtime.X}})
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
      <Modal open title="Đang kiểm tra bản ghi…" onClose={onDone}>
        <Spinner label="Đang tìm tham số ngày trong thao tác vừa ghi…" />
      </Modal>
    );
  }

  return (
    <Modal
      open
      title="Bản ghi có nhập ngày"
      onClose={onDone}
      footer={
        <>
          <Button variant="ghost" onClick={onDone} disabled={apply.isPending}>Giữ cố định</Button>
          <Button onClick={() => apply.mutate()} disabled={apply.isPending}>
            {apply.isPending ? "Đang lưu…" : "Lưu"}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-sm text-muted">
        Trợ lý thấy bạn nhập ngày khi thao tác. Bạn muốn <b>truyền ngày động</b> để mỗi lần chạy
        tự đúng kỳ, hay giữ đúng ngày đã ghi?
      </p>
      <div className="flex flex-col gap-3">
        {dateSug.map((s) => {
          const c = choiceOf(s.param);
          return (
            <div key={s.param} className="rounded-xl border border-line bg-card-2 p-3">
              <div className="mb-2 flex items-center gap-2 text-sm">
                <code className="rounded bg-card px-1.5 py-0.5 text-xs text-ink">{s.param}</code>
                <span className="text-muted">đã ghi: {s.current || "—"}</span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label={`Cách nhập ${s.param}`}
                  value={c.mode}
                  onChange={(e) => setChoices((m) => ({ ...m, [s.param]: { ...c, mode: e.target.value as Choice["mode"] } }))}
                  className="rounded-lg border border-line bg-card px-2 py-1.5 text-sm text-ink"
                >
                  <option value="runtime">User nhập mỗi lần chạy</option>
                  <option value="relative">Lịch sẵn (tự động theo kỳ)</option>
                  <option value="keep">Giữ cố định ({s.current || "ngày đã ghi"})</option>
                </select>
                {c.mode === "relative" && (
                  <select
                    aria-label={`Mốc tương đối ${s.param}`}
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
        <p className="mt-3 text-sm text-status-err">Không lưu được cấu hình ngày. Thử lại.</p>
      )}
    </Modal>
  );
}
