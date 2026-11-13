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
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  title: { id: "teach.recording-studio-review-page.title", defaultMessage: "Xem lại bản ghi", description: "Tiêu đề màn xem lại thao tác đã dạy" },
  missingIds: { id: "teach.recording-studio-review-page.missing-ids", defaultMessage: "Thiếu mã kỹ năng hoặc mã bản ghi trên đường dẫn.", description: "Lỗi: URL thiếu mã kỹ năng hoặc mã bản ghi" },
  edit: { id: "teach.recording-studio-review-page.edit", defaultMessage: "Sửa các bước", description: "Nút sang màn sửa các bước" },
});

export function RecordingStudioReviewPage() {
  const { skillId, recordingId } = useParams<{ skillId: string; recordingId: string }>();
  const navigate = useNavigate();

  if (!skillId || !recordingId) {
    return (
      <div className="ao-rise">
        <PageHeader title={t(MSG.title)} />
        <ErrorNote message={t(MSG.missingIds)} />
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
          {t(MSG.edit)}
        </Button>
      </div>

      <RecordingReview skillId={skillId} recordingId={recordingId} onBack={() => navigate(studioPath)} />

      <div className="mt-4">
        <RecordingVersionsPanel skillId={skillId} recordingId={recordingId} />
      </div>
    </div>
  );
}
