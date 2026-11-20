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
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/lib/api";
import { Badge, Button, Card, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { StepEditorTable } from "@/components/recording/StepEditorTable";
import {
  boundaryIndex, bindDate, fromRecording, insertAfter, makeBoundary, makeScreenshot, move, remove, screenshotIssues,
  setMaskText, setScreenshot, setSelector, setValue, toPayloadSteps, type DateParam, type EditableStep,
} from "@/components/recording/stepEditorModel";
import { recordingApi, recordingErrorMessage, type RecordingUpdateResult } from "@/lib/recordingApi";
import { defineMessages, t, tNode } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.recording-studio-edit-page.title", defaultMessage: "Sửa các bước", description: "Tiêu đề màn sửa các bước của thao tác đã dạy" },
  missingIds: { id: "teach.recording-studio-edit-page.missing-ids", defaultMessage: "Thiếu mã kỹ năng hoặc mã bản ghi trên đường dẫn.", description: "Lỗi: URL thiếu mã kỹ năng hoặc mã bản ghi" },
  back: { id: "teach.recording-studio-edit-page.back", defaultMessage: "← Xem lại bản ghi", description: "Nút quay về màn xem lại bản ghi" },
  desc: { id: "teach.recording-studio-edit-page.desc", defaultMessage: "Đổi thứ tự, sửa dấu nhận biết, gán khoảng ngày động, chèn bước chụp ảnh, hoặc bỏ bước không cần.", description: "Mô tả màn sửa các bước" },
  fixShots: { id: "teach.recording-studio-edit-page.fix-screenshots", defaultMessage: "Sửa lỗi ở các bước chụp ảnh trước khi lưu.", description: "Lý do khoá nút lưu: còn bước Chụp ảnh sai tên / thiếu dấu nhận biết" },
  loading: { id: "teach.recording-studio-edit-page.loading", defaultMessage: "Đang tải bản ghi…", description: "Spinner khi tải bản ghi" },
  openError: { id: "teach.recording-studio-edit-page.open-error", defaultMessage: "Không mở được bản ghi.", description: "Lỗi mở bản ghi" },
  forked: { id: "teach.recording-studio-edit-page.forked", defaultMessage: "Bản đang dùng không bị ghi đè. Hệ thống đã tạo <b>bản nháp v{version}</b> với thay đổi của bạn — bạn đang sửa tiếp trên bản nháp đó. Muốn đưa vào dùng thì vào “Xem lại bản ghi” và chọn “Dùng bản này”.", description: "Thông báo đã tạo bản nháp mới thay vì ghi đè; {version} = số phiên bản, <b> = chữ đậm" },
  saveError: { id: "teach.recording-studio-edit-page.save-error", defaultMessage: "Không lưu được thay đổi.", description: "Lỗi lưu thay đổi" },
  saved: { id: "teach.recording-studio-edit-page.saved", defaultMessage: "Đã lưu thay đổi.", description: "Thông báo đã lưu" },
  version: { id: "teach.recording-studio-edit-page.version", defaultMessage: "Bản v{version}", description: "Huy hiệu số phiên bản" },
  stepCount: { id: "teach.recording-studio-edit-page.step-count", defaultMessage: "{n, plural, other {# bước}}", description: "Huy hiệu số bước; {n} = số bước" },
  steps: { id: "teach.recording-studio-edit-page.steps", defaultMessage: "Các bước", description: "Tiêu đề thẻ danh sách bước" },
  addMarker: { id: "teach.recording-studio-edit-page.add-marker", defaultMessage: "Thêm mốc “hết pha đăng nhập”", description: "Nút thêm mốc kết thúc phần đăng nhập" },
  markerAt: { id: "teach.recording-studio-edit-page.marker-at", defaultMessage: "Mốc “hết pha đăng nhập” đang ở vị trí {pos}. Di chuyển được bằng nút lên/xuống; bỏ hẳn mốc thì cần ghi lại bản mới (API hiện chưa có đường xóa mốc).", description: "Giải thích vị trí mốc đăng nhập; {pos} = vị trí (từ 1)" },
  saving: { id: "teach.recording-studio-edit-page.saving", defaultMessage: "Đang lưu…", description: "Nút lưu khi đang lưu" },
  save: { id: "teach.recording-studio-edit-page.save", defaultMessage: "Lưu thay đổi", description: "Nút lưu thay đổi" },
  reset: { id: "teach.recording-studio-edit-page.reset", defaultMessage: "Hoàn tác về bản đã lưu", description: "Nút hoàn tác về bản đã lưu" },
});

export function RecordingStudioEditPage() {
  const { skillId, recordingId } = useParams<{ skillId: string; recordingId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [steps, setSteps] = useState<EditableStep[] | null>(null);
  const [forked, setForked] = useState<RecordingUpdateResult | null>(null);
  const shotIssues = useMemo(() => screenshotIssues(steps ?? []), [steps]);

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
        <PageHeader title={t(MSG.title)} />
        <ErrorNote message={t(MSG.missingIds)} />
      </div>
    );
  }

  const reviewPath = `/recording-studio/${encodeURIComponent(skillId)}/recordings/${encodeURIComponent(recordingId)}/review`;
  const back = <Button variant="ghost" onClick={() => navigate(reviewPath)}>{t(MSG.back)}</Button>;
  const marker = steps ? boundaryIndex(steps) : -1;

  return (
    <div className="ao-rise">
      <PageHeader
        title={t(MSG.title)}
        desc={t(MSG.desc)}
        actions={back}
      />

      {detail.isLoading && <Spinner label={t(MSG.loading)} />}
      {detail.isError && <ErrorNote message={recordingErrorMessage(detail.error, t(MSG.openError))} />}

      {forked?.recording_id && (
        <div className="mb-4 rounded-xl bg-status-info-bg px-4 py-3 text-sm text-status-info" role="status">
          {tNode(MSG.forked, { version: String(forked.version ?? ""), b: (chunks) => <span className="font-semibold">{chunks}</span> })}
        </div>
      )}

      {save.isError && (
        <div className="mb-4">
          <ErrorNote message={recordingErrorMessage(save.error, t(MSG.saveError))} />
        </div>
      )}
      {save.isSuccess && !forked && (
        <div className="mb-4 rounded-xl bg-status-ok-bg px-4 py-3 text-sm text-status-ok" role="status">
          {t(MSG.saved)}
        </div>
      )}

      {detail.data && steps && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Badge className="bg-line-soft text-muted">{t(MSG.version, { version: String(detail.data.version) })}</Badge>
            <Badge className="bg-line-soft text-muted">{detail.data.status}</Badge>
            <Badge className="bg-line-soft text-muted">{t(MSG.stepCount, { n: steps.filter((s) => s.seq >= 0).length })}</Badge>
          </div>

          <Card className="mb-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-sm font-semibold text-ink">{t(MSG.steps)}</h2>
              {marker < 0 && (
                <Button variant="ghost" onClick={() => setSteps([...steps, makeBoundary()])}>
                  {t(MSG.addMarker)}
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
              onInsertScreenshot={(index) => setSteps((prev) => (prev ? insertAfter(prev, index, makeScreenshot(prev)) : prev))}
              onScreenshotChange={(id, patch) => setSteps((prev) => (prev ? setScreenshot(prev, id, patch) : prev))}
              onMaskChange={(id, text) => setSteps((prev) => (prev ? setMaskText(prev, id, text) : prev))}
              screenshotIssues={shotIssues}
            />
            {marker >= 0 && (
              <p className="mt-3 border-t border-line-soft pt-3 text-xs text-muted">
                {t(MSG.markerAt, { pos: marker + 1 })}
              </p>
            )}
          </Card>

          <div className="flex flex-wrap items-center gap-3">
            <Button disabled={save.isPending || shotIssues.size > 0} onClick={() => save.mutate()}>
              {t(save.isPending ? MSG.saving : MSG.save)}
            </Button>
            <Button variant="ghost" onClick={() => setSteps(fromRecording(detail.data.recorded_steps ?? []))}>
              {t(MSG.reset)}
            </Button>
            {shotIssues.size > 0 && <p className="text-xs text-status-err" role="status">{t(MSG.fixShots)}</p>}
          </div>
        </>
      )}
    </div>
  );
}
