/**
 * Bậc độ rộng khung nội dung theo ROUTE — khai ở MỘT nơi, `AppShell` đọc (không `max-w-*` riêng
 * từng trang, #1680). Trước đây mọi trang bọc trong `max-w-6xl` (1152px) nên màn làm việc (Dạy việc
 * hai cột, bảng, nhật ký, sơ đồ tổ chức) bị bó hẹp, trống hai bên ở màn rộng.
 *
 *  • standard — mặc định (trang đọc, thẻ, biểu mẫu): giữ nguyên 72rem như cũ, KHÔNG đổi trang nào chưa khai.
 *  • wide     — trang làm việc: tới 100rem (1600px). Dưới ~1500px khung bị viewport giới hạn nên
 *               hiển thị y như standard; chỉ giãn ra ở màn rộng.
 * (Chưa có route nào cần bậc "prose" hẹp hơn standard nên chưa khai — thêm khi có nhu cầu thật.)
 * Độ rộng là token `--container-page*` trong styles.css (`max-w-page`, `max-w-page-wide`).
 */
import { matchPath } from "react-router-dom";

export type PageWidthTier = "standard" | "wide";

export const PAGE_WIDTH_CLASS: Readonly<Record<PageWidthTier, string>> = {
  standard: "max-w-page",
  wide: "max-w-page-wide",
};

/** Mẫu route (cú pháp react-router) của các trang làm việc cần khung rộng. */
const WIDE_ROUTES: readonly string[] = [
  "/workflows/new/*", // Dạy việc: chat + panel bài học (kể cả /workflows/new/:sessionId)
  "/workflows/drafts", // bản nháp đội nhóm
  "/workflows/:id/run", // chạy quy trình
  "/templates/:id/run",
  "/runs", // lịch sử chạy (bảng)
  "/runs/:id/audit", // nhật ký của một lượt chạy
  "/audit", // nhật ký toàn hệ thống
  "/workforce/org-chart", // sơ đồ tổ chức
  "/kb-admin", // quản trị kho văn bản (bảng)
  "/recording-studio/:skillId/recordings/:recordingId/edit", // sửa các bước ghi (bảng bước + so sánh phiên bản); review/trang kỹ năng giữ standard
  "/content-safety",
  "/admin/*", // bảng quản trị
];

export function pageWidthTier(pathname: string): PageWidthTier {
  return WIDE_ROUTES.some((pattern) => matchPath({ path: pattern, end: true }, pathname) !== null)
    ? "wide"
    : "standard";
}
