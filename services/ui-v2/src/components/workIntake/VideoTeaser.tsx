/**
 * Video "Oshin số là gì" (spec work-intake T-16; prototype `.video`, P:220). OQ-13: chủ dự án gửi video 2026-12-16
 * (#3245) ⇒ MỘT nguồn URL + MỘT hộp phát, dùng chung cho thẻ «Xem video» ở Tổng quan và khối video ở bước Kể việc.
 * File tĩnh `public/videos/oshin-intro.mp4` (faststart ⇒ phát ngay khi tải dần).
 */
import { useState } from "react";
import { Modal } from "@/components/sessions/Modal";
import { defineMessages, t } from "@/lib/i18n";

export const OSHIN_INTRO_VIDEO_URL = "/videos/oshin-intro.mp4";

const MSG = defineMessages({
  title: { id: "work.intake.video.title", defaultMessage: "Oshin số là gì và hợp với việc nào?", description: "Tiêu đề khối video (P:220)" },
  hint: { id: "work.intake.video.hint", defaultMessage: "Video 2 phút, nên xem trước khi điền", description: "Dòng phụ khối video (P:220); video dài 2:16 (#3245)" },
  dialog: { id: "work.intake.video.dialog", defaultMessage: "Oshin số là gì", description: "Tiêu đề hộp phát video giới thiệu Oshin số (#3245)" },
});

/** Hộp phát video giới thiệu; `open=false` ⇒ không gắn `<video>` (không tải file khi chưa bấm). */
export function IntroVideoDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  return (
    <Modal open={open} onClose={onClose} title={t(MSG.dialog)} size="lg">
      {open && (
        <video src={OSHIN_INTRO_VIDEO_URL} controls autoPlay playsInline preload="metadata" className="w-full rounded-lg bg-black" />
      )}
    </Modal>
  );
}

export function VideoTeaser() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="wi-video" onClick={() => setOpen(true)}>
        <i />
        <span><b>{t(MSG.title)}</b><small>{t(MSG.hint)}</small></span>
      </button>
      <IntroVideoDialog open={open} onClose={() => setOpen(false)} />
    </>
  );
}
