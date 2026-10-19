/**
 * Màn "Sửa các bước" — `/recording-studio/:skillId/recordings/:recordingId/edit`
 * (parity màn sửa recording của v2).
 *
 * **Copy-on-write (T-31) phải được tôn trọng ở FE.** Khi bản ghi đang `active`, backend
 * KHÔNG sửa tại chỗ: nó snapshot bước cũ rồi tạo một bản `draft` MỚI và trả
 * `{copy_on_write:true, recording_id:<mới>}`. Màn này **đi theo id mới** (điều hướng
 * `replace`) rồi nói rõ đã tạo bản nháp; giữ id cũ sẽ khiến lần lưu sau ghi vào hàng
 * đã đóng băng mà ca làm đang replay — đúng loại silent-wrong rules §0 cấm.
 * (Vì thế dùng `recordingApi.updateRecording` chứ không `api.recordingUpdateSteps`,
 * hàm đó trả `void` nên mất thông tin này.)
 */
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { Badge, Button, Card, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { StepEditorTable } from "@/components/recording/StepEditorTable";
import {
  boundaryIndex, bindDate, fromRecording, makeBoundary, move, remove, setSelector, setValue,
  toPayloadSteps, type DateParam, type EditableStep,
} from "@/components/recording/stepEditorModel";
import { recordingApi, recordingErrorMessage, type RecordingUpdateResult } from "@/lib/recordingApi";

export function RecordingStudioEditPage() {
  const { skillId, recordingId } = useParams<{ skillId: string; recordingId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [steps, setSteps] = useState<EditableStep[] | null>(null);
  const [forked, setForked] = useState<RecordingUpdateResult | null>(null);

  const detail = useQuery({
    queryKey: ["recording", skillId, recordingId],
    queryFn: () => api.recordingGet(skillId!, recordingId!),
    enabled: Boolean(skillId && recordingId),
  });

  // Nạp bước vào state sửa một lần cho mỗi bản ghi (đổi id ⇒ nạp lại).
  useEffect(() => {
    if (detail.data) setSteps(fromRecording(detail.data.recorded_steps ?? []));
  }, [detail.data]);

  const save = useMutation<RecordingUpdateResult>({
    mutationFn: () => {
      const current = steps ?? [];
      const marker = boundaryIndex(current);
      return recordingApi.updateRecording(skillId!, recordingId!, {
        recorded_steps: toPayloadSteps(current),
        // Chỉ gửi khi mốc tồn tại: backend coi `null` là "không đổi" (không phải "xóa"),
        // nên gửi null không xóa được mốc — nói rõ bằng chữ thay vì giả vờ xóa được.
        ...(marker >= 0 ? { session_phase_end: marker } : {}),
      });
    },
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["recording"] });
      queryClient.invalidateQueries({ queryKey: ["recordings", skillId] });
      if (result.copy_on_write && result.recording_id && result.recording_id !== recordingId) {
        setForked(result);
        navigate(
          `/recording-studio/${encodeURIComponent(skillId!)}/recordings/${encodeURIComponent(result.recording_id)}/edit`,
          { replace: true },
        );
      }
    },
  });

  if (!skillId || !recordingId) {
    return (
      <div className="ao-rise">
        <PageHeader title="Sửa các bước" />
        <ErrorNote message="Thiếu mã kỹ năng hoặc mã bản ghi trên đường dẫn." />
      </div>
    );
  }

  const reviewPath = `/recording-studio/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/review`;
  const back = <Button variant="ghost" onClick={() => navigate(reviewPath)}>← Xem lại bản ghi</Button>;
  const marker = steps ? boundaryIndex(steps) : -1;

  return (
    <div className="ao-rise">
      <PageHeader
        title="Sửa các bước"
        desc="Đổi thứ tự, sửa dấu nhận biết, gán khoảng ngày động, hoặc bỏ bước không cần."
        actions={back}
      />

      {detail.isLoading && <Spinner label="Đang tải bản ghi…" />}
      {detail.isError && <ErrorNote message={recordingErrorMessage(detail.error, "Không mở được bản ghi.")} />}

      {forked?.recording_id && (
        <div className="mb-4 rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
          Bản đang dùng không bị ghi đè. Hệ thống đã tạo <span className="font-semibold">bản nháp v{forked.version}</span>{" "}
          với thay đổi của bạn — bạn đang sửa tiếp trên bản nháp đó. Muốn đưa vào dùng thì vào “Xem lại bản ghi” và chọn
          “Dùng bản này”.
        </div>
      )}

      {save.isError && (
        <div className="mb-4">
          <ErrorNote message={recordingErrorMessage(save.error, "Không lưu được thay đổi.")} />
        </div>
      )}
      {save.isSuccess && !forked && (
        <div className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          Đã lưu thay đổi.
        </div>
      )}

      {detail.data && steps && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Badge className="bg-line-soft text-muted">Bản v{detail.data.version}</Badge>
            <Badge className="bg-line-soft text-muted">{detail.data.status}</Badge>
            <Badge className="bg-line-soft text-muted">{steps.filter((s) => s.seq >= 0).length} bước</Badge>
          </div>

          <Card className="mb-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">Các bước</h2>
              {marker < 0 && (
                <Button variant="ghost" onClick={() => setSteps([...steps, makeBoundary()])}>
                  Thêm mốc “hết pha đăng nhập”
                </Button>
              )}
            </div>
            <StepEditorTable
              steps={steps}
              onMove={(index, delta) => setSteps((prev) => (prev ? move(prev, index, delta) : prev))}
              onRemove={(id) => setSteps((prev) => (prev ? remove(prev, id) : prev))}
              onSelectorChange={(id, value) => setSteps((prev) => (prev ? setSelector(prev, id, value) : prev))}
              onValueChange={(id, value) => setSteps((prev) => (prev ? setValue(prev, id, value) : prev))}
              onDateBind={(id, param: DateParam | "") => setSteps((prev) => (prev ? bindDate(prev, id, param) : prev))}
            />
            {marker >= 0 && (
              <p className="mt-3 border-t border-line-soft pt-3 text-xs text-muted">
                Mốc “hết pha đăng nhập” đang ở vị trí {marker + 1}. Di chuyển được bằng nút lên/xuống; bỏ hẳn mốc thì
                cần ghi lại bản mới (API hiện chưa có đường xóa mốc).
              </p>
            )}
          </Card>

          <div className="flex flex-wrap items-center gap-3">
            <Button disabled={save.isPending} onClick={() => save.mutate()}>
              {save.isPending ? "Đang lưu…" : "Lưu thay đổi"}
            </Button>
            <Button variant="ghost" onClick={() => setSteps(fromRecording(detail.data.recorded_steps ?? []))}>
              Hoàn tác về bản đã lưu
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
