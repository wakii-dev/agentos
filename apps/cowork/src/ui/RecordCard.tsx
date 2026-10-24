/**
 * "Ghi thao tác trên máy" — the recording card of the Máy này panel, split out
 * of `MachinePanel.tsx` so both stay within the component size budget.
 *
 * With a teach request (`rai-cowork://record?…`, R-4) the card says which step
 * it records for ("Ghi cho bước: …") and the start address is prefilled — but
 * nothing starts until the person presses "Bắt đầu ghi". "Ghi tự do" drops the
 * request and the card is the free recording again.
 */
import { Loader2, Play, Square } from "lucide-react";

import { Button, Card, Field, TextInput } from "@/components/ui";

import { describeRecordProgress } from "../machine";
import { type RecordRequest, describeRecordFor } from "../recordRequest";
import type { useRecording } from "./useRecording";

export function RecordCard({ rec, busy, request, onDismiss }: {
  rec: ReturnType<typeof useRecording>;
  busy: boolean;
  request: RecordRequest | null;
  onDismiss: () => void;
}) {
  return (
    <Card>
      <h3 className="text-sm font-semibold text-ink">Ghi thao tác trên máy</h3>
      {request && (
        <div
          data-testid="record-for-step"
          className="mt-2 flex items-center justify-between gap-2 rounded-xl bg-status-info-bg px-3 py-2"
        >
          <p className="text-sm font-medium text-status-info">{describeRecordFor(request)}</p>
          {!rec.recording && (
            <Button variant="ghost" className="px-2 py-1 text-xs" data-testid="record-for-step-dismiss" onClick={onDismiss}>
              Ghi tự do
            </Button>
          )}
        </div>
      )}
      <p className="mt-1 text-xs text-muted">
        Bấm “Bắt đầu ghi”: trình duyệt mở một tab mới (mở sẵn trang bắt đầu nếu anh chị điền). Làm
        một lượt như thường trong tab đó (kể cả nhập OTP) rồi bấm “Dừng ghi”. Mật khẩu và OTP
        không được lưu lại.
      </p>
      <div className="mt-3 flex flex-col gap-3">
        <Field label="Trang bắt đầu (không bắt buộc)" id="record-start-url">
          <TextInput
            id="record-start-url"
            data-testid="record-start-url"
            placeholder="https://hoadondientu.gdt.gov.vn/"
            value={rec.startUrl}
            onChange={(event) => rec.setStartUrl(event.target.value)}
          />
        </Field>
        {rec.recording ? (
          <>
            <p className="text-sm text-ink" data-testid="record-progress" role="status">
              {describeRecordProgress(rec.progress)}
            </p>
            <Button variant="danger" data-testid="record-stop" disabled={busy} onClick={rec.end}>
              <Square className="h-4 w-4" aria-hidden="true" />Dừng ghi
            </Button>
          </>
        ) : (
          <Button data-testid="record-start" disabled={busy} aria-busy={rec.starting} onClick={rec.begin}>
            {rec.starting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />Đang mở trình duyệt…
              </>
            ) : (
              <>
                <Play className="h-4 w-4" aria-hidden="true" />Bắt đầu ghi
              </>
            )}
          </Button>
        )}
      </div>
    </Card>
  );
}
