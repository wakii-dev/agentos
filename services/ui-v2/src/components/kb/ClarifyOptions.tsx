/**
 * Lựa chọn ĐÓNG khi cùng một phạm vi có nhiều mục quy định cho các trường hợp
 * khác nhau (R-31, verdict `needs_clarify`): bot hỏi lại, người dùng bấm một mục
 * — hệ thống KHÔNG BAO GIỜ tự chọn giúp. Cùng khuôn với `ScopeOptions` để hai
 * kiểu hỏi lại nhìn và bấm giống nhau.
 *
 * Hai loại nút, phân biệt bằng `section_id` (spec kb-clarify-intent-first):
 *  - TRƯỜNG HỢP (R-3): nhãn là từ phân biệt do backend rút ra ("nhân sự chính
 *    thức"), tên văn bản là chú thích phụ. FE không tự rút gọn nhãn.
 *  - LỐI THOÁT (R-4): mục cuối, `section_id === CLARIFY_ESCAPE_SECTION_ID`. Tách
 *    bằng một đường kẻ + tông chữ nhạt hơn vì nó KHÔNG phải một trường hợp quy
 *    định; không có tên văn bản để hiện. Danh sách đóng mà thiếu nút này là bẫy:
 *    người không thấy trường hợp của mình sẽ không bấm được gì.
 *
 * Hai chắn của `kb-quality-wave-2` (R-5 + R-7), đều là **hiển thị phòng vệ** —
 * backend vẫn là chỗ sửa thật (`kb_clarify` dựng nhãn sạch và tự thêm lối thoát
 * ở cả hai chỗ phát hỏi lại; `may_ask` chặn tập rỗng):
 *  1. **R-5 (f)** — nhãn nút đi qua `withoutCellCoords`. `scrub_frame` đã dọn
 *     `clarify_options.label` cho lượt mới, nhưng hội thoại ghi TRƯỚC đợt này
 *     replay nguyên chuỗi cũ, và một nhãn chỉ-là-toạ-độ sau khi dọn thành `""`
 *     ⇒ nút TRẮNG, bấm được mà không đọc được. Nút như vậy bị BỎ, không hiện.
 *  2. **R-7** — danh sách đóng không bao giờ là đường cùng: còn trường hợp thật
 *     mà thiếu lối thoát (dòng cũ, hoặc nhãn lối thoát bị dọn mất) ⇒ tự thêm lại
 *     lối thoát bằng ĐÚNG sentinel + đúng câu của persona. Ngược lại, không còn
 *     trường hợp thật nào thì KHÔNG hiện mỗi lối thoát một mình — một "lựa chọn"
 *     duy nhất là lựa chọn giả; lời hỏi lại trong `reply` vẫn còn đó để người
 *     dùng nói lại cho rõ.
 */
import { clarifyEscapeLabel, TIM } from "@/lib/kbLabels";
import { withoutCellCoords } from "@/lib/kbCellCoords";
import {
  CLARIFY_ESCAPE_SECTION_ID, isClarifyEscape, type KbClarifyOption,
} from "@/lib/kbTypes";
import { Button } from "@/components/ui";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  group: { id: "kb.clarify-options.group", defaultMessage: "Chọn mục quy định", description: "aria-label nhóm lựa chọn mục" },
});

/** Lối thoát R-4 dựng ở FE khi danh sách nhận được không có — xem §2 docstring. */
function escapeOption(): KbClarifyOption {
  return {
    section_id: CLARIFY_ESCAPE_SECTION_ID,
    label: clarifyEscapeLabel(),
    document_title: "",
  };
}

/** Nhãn hiển thị của một lựa chọn, đã sạch toạ độ ô (R-5 (f)). */
function optionLabel(option: KbClarifyOption): string {
  return withoutCellCoords(option.label).trim();
}

export function ClarifyOptions({
  options, onPick, disabled,
}: {
  options: KbClarifyOption[];
  onPick: (option: KbClarifyOption) => void;
  disabled?: boolean;
}) {
  // Trường hợp THẬT = không phải lối thoát VÀ còn nhãn đọc được sau khi dọn.
  const cases = options.filter((option) => !isClarifyEscape(option) && optionLabel(option));
  if (!cases.length) return null;

  const received = options.find(isClarifyEscape);
  const escape = received && optionLabel(received) ? received : escapeOption();
  return (
    <div className="mt-3 rounded-xl bg-status-info-bg/50 p-3">
      <p className="text-xs font-semibold text-ink">{TIM.clarifyTitle}</p>
      <div className="mt-2 flex flex-col items-start gap-2" role="group" aria-label={t(MSG.group)}>
        {cases.map((option) => {
          const label = optionLabel(option);
          const title = withoutCellCoords(option.document_title).trim();
          return (
            <Button
              key={option.section_id}
              type="button"
              variant="ghost"
              disabled={disabled}
              onClick={() => onPick(option)}
              className="justify-start whitespace-normal text-left"
            >
              <span>
                {label}
                {title && title !== label && (
                  <span className="ml-1 text-xs font-normal text-muted">({title})</span>
                )}
              </span>
            </Button>
          );
        })}
        <Button
          key={escape.section_id}
          type="button"
          variant="ghost"
          disabled={disabled}
          onClick={() => onPick(escape)}
          className="mt-1 justify-start whitespace-normal border-t border-line-soft pt-2 text-left text-xs text-muted"
        >
          <span>{optionLabel(escape)}</span>
        </Button>
      </div>
    </div>
  );
}
