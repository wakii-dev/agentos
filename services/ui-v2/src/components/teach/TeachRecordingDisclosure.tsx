/**
 * Mục gập "Các bước đã ghi, tham số và kỳ vọng" của thẻ bước máy — nhúng editor DUY NHẤT
 * của bản ghi (`components/recording/RecordingEditor`, host `teach`; spec
 * `teach-recorded-workflow-e2e` R-3 · R-4 · R-5, ADR `adr-recording-step-list-not-opchain-surface`).
 *
 * Editor chỉ được gắn khi mở mục (nó tự nạp bước + schema tham số của bản ghi), để thẻ
 * đóng không bắn request. `open` là trạng thái gập/mở của giao diện — không phải dữ liệu
 * bản nháp (bản nháp sống ở `teachReducer`; bản ghi sống ở server).
 */
import { useState } from "react";
import { RecordingEditor } from "@/components/recording/RecordingEditor";
import type { RecordingStepListSaved } from "@/lib/recordingStepsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  summary: { id: "teach.recording-disclosure.summary", defaultMessage: "Các bước đã ghi, tham số và kỳ vọng", description: "Tiêu đề mục gập trình sửa bản ghi" },
});

export function TeachRecordingDisclosure({
  recordingId, onSaved,
}: { recordingId: string; onSaved?: (saved: RecordingStepListSaved) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="mt-3 rounded-lg border border-line bg-card px-3 py-2"
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary className="cursor-pointer text-sm font-medium text-ink">{t(MSG.summary)}</summary>
      {open && (
        <div className="mt-2">
          <RecordingEditor recordingId={recordingId} host="teach" onVersionChange={onSaved} />
        </div>
      )}
    </details>
  );
}
