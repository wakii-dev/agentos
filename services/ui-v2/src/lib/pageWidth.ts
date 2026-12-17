/**
 * Bậc độ rộng khung nội dung theo ROUTE — khai ở MỘT nơi, `AppShell` đọc (không `max-w-*` riêng
 * từng trang, #1680). Trước đây mọi trang bọc trong `max-w-6xl` (1152px) nên màn làm việc (Dạy việc
 * hai cột, bảng, nhật ký, sơ đồ tổ chức) bị bó hẹp, trống hai bên ở màn rộng.
 *
 *  • standard — mặc định (trang đọc, thẻ, biểu mẫu): giữ nguyên 72rem như cũ, KHÔNG đổi trang nào chưa khai.
 *  • wide     — trang làm việc: tới 100rem (1600px). Dưới ~1500px khung bị viewport giới hạn nên
 *               hiển thị y như standard; chỉ giãn ra ở màn rộng.
 *  • bleed    — trang tự vẽ nền và lề của chính nó (luồng kể việc "Đăng ký Oshin số", spec work-intake AD-13):
 *               không max-width, `<main>` bỏ lề trong để nền giấy của `.wi-root` chạm sát sidebar/thanh trên;
 *               `.wi-wrap` của trang tự canh giữa, breakpoint là `@container wi` theo khung này.
 * (Chưa có route nào cần bậc "prose" hẹp hơn standard nên chưa khai — thêm khi có nhu cầu thật.)
 * Độ rộng là token `--container-page*` trong styles.css (`max-w-page`, `max-w-page-wide`).
 */
import { matchPath } from "react-router-dom";

export type PageWidthTier = "standard" | "wide" | "bleed";

export const PAGE_WIDTH_CLASS: Readonly<Record<PageWidthTier, string>> = {
  standard: "max-w-page",
  wide: "max-w-page-wide",
  bleed: "max-w-none",
};

/** Lề trong của `<main>` theo bậc — CÙNG bảng bậc với độ rộng (một nơi); bleed không có lề trong. */
const MAIN_GUTTER = "px-4 pt-7 sm:px-7 lg:px-10 lg:pt-9";
export const PAGE_GUTTER_CLASS: Readonly<Record<PageWidthTier, string>> = {
  standard: MAIN_GUTTER,
  wide: MAIN_GUTTER,
  bleed: "",
};

/** Luồng kể việc của "Đăng ký Oshin số" (Tổng quan + 3 bước) — trang tự vẽ nền (AD-13). Màn Portal (mine, chi
 *  tiết, quản lý) KHÔNG ở đây: chúng dùng design system Portal (AD-20). */
const BLEED_ROUTES: readonly string[] = [
  "/work-intake",
  "/work-intake/new",
  "/work-intake/:id/story",
  "/work-intake/:id/questions",
  "/work-intake/:id/six-clear",
];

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
  "/insights", // Giá trị & điểm nghẽn: chỉ tab Tổng quan (ticket theo phòng) cần rộng; /insights/:tab khác giữ standard
  "/insights/overview",
  "/admin/*", // bảng quản trị
];

const matches = (patterns: readonly string[], pathname: string): boolean =>
  patterns.some((pattern) => matchPath({ path: pattern, end: true }, pathname) !== null);

export function pageWidthTier(pathname: string): PageWidthTier {
  if (matches(BLEED_ROUTES, pathname)) return "bleed";
  return matches(WIDE_ROUTES, pathname) ? "wide" : "standard";
}
