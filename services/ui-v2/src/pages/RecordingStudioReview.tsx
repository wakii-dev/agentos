/**
 * Màn "Xem lại bản ghi" — `/recording-studio/:skillId/recordings/:recordingId/review`
 * (parity màn xem lại recording của v2).
 *
 * TÁI DÙNG `components/wizard/RecordingReview` (liệt kê bước · tham số chạy thử ·
 * chạy thử + poll tới trạng thái cuối · link tải tệp) và chỉ thêm phần v2 có mà
 * wizard chưa có: danh sách phiên bản + so sánh + quay về bản cũ, cùng lối sang
 * màn sửa bước.
 */
import { useNavigate, useParams } from "react-router-dom";
import { Button, ErrorNote, PageHeader } from "@/components/ui";
import { RecordingReview } from "@/components/wizard/RecordingReview";
import { RecordingVersionsPanel } from "@/components/recording/RecordingVersionsPanel";

export function RecordingStudioReviewPage() {
  const { skillId, recordingId } = useParams<{ skillId: string; recordingId: string }>();
  const navigate = useNavigate();

  if (!skillId || !recordingId) {
    return (
      <div className="ao-rise">
        <PageHeader title="Xem lại bản ghi" />
        <ErrorNote message="Thiếu mã kỹ năng hoặc mã bản ghi trên đường dẫn." />
      </div>
    );
  }

  const studioPath = `/recording-studio/${encodeURIComponent(skillId)}`;

  return (
    <div className="ao-rise">
      <div className="mb-4 flex flex-wrap items-center justify-end gap-2">
        <Button
          variant="ghost"
          onClick={() => navigate(`${studioPath}/recordings/${encodeURIComponent(recordingId)}/edit`)}
        >
          Sửa các bước
        </Button>
      </div>

      <RecordingReview skillId={skillId} recordingId={recordingId} onBack={() => navigate(studioPath)} />

      <div className="mt-4">
        <RecordingVersionsPanel skillId={skillId} recordingId={recordingId} />
      </div>
    </div>
  );
}
