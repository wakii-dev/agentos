/**
 * Toạ độ ô bảng tính không được hiện ra cho người dùng — R-5 của
 * `kb-quality-wave-2`. Đây là bản mirror DISPLAY-ONLY của
 * `services/runtime/ai/kb_cell_coords.py :: without_coords`.
 *
 * **Bản sửa thật nằm ở backend**, không ở đây: `kb_citation_compact.section_label`
 * dựng nhãn sạch ngay lúc SINH, và `kb_cell_coords.scrub_frame` dọn cả frame
 * `done` TRƯỚC khi ghi `kb_message` (`kb_answer_frames.emit_done`) — nên nhãn,
 * đoạn trích, nút hỏi lại và nhãn phạm vi của mọi lượt MỚI đều đã sạch, và FE
 * KHÔNG tự dựng lại nhãn (2-D handoff §8: "FE must read `section_label` and stop
 * slicing `section_path` itself — one label source").
 *
 * Vậy vì sao vẫn cần lớp này? Vì có hai nguồn FE đọc mà backfill chưa chạm:
 *  1. **dòng `kb_message` ghi TRƯỚC đợt này** — `scrub_frame` chỉ dọn lúc ghi,
 *     nên hội thoại cũ mở lại và **dialog chi tiết Đánh giá** (R-5 (e)) vẫn đọc
 *     đúng chuỗi đã lưu kèm "dòng 154";
 *  2. **đường đọc FAQ của màn quản trị** (`services/api/_kb_faq_db.py`) vẫn trả
 *     thang mục thô — nợ TD-04xx do 2-D ghi lại, ngoài phạm vi 2-D và 3-A.
 *
 * Nên đây là **chắn hiển thị cuối**: chỉ BỎ phần địa chỉ ô, không bao giờ bịa
 * nhãn thay thế (`scrub` của backend có thể đặt tên dòng vì nó còn chứng cứ của
 * lượt đó; FE không có ⇒ chỉ bỏ, giống đúng `without_coords`).
 *
 * Phạm vi hẹp CÓ CHỦ Ý, bám sát backend: chỉ địa chỉ bảng tính
 * (`dòng <số>`, `cột <một chữ cái>`, `sheet <số>`). TÊN cột không bao giờ bị đụng
 * — "cột Mức (VNĐ)" chính là cách người ta gọi dữ liệu và là điều R-3 yêu cầu —
 * nên `cột` chỉ được coi là toạ độ khi theo sau là ĐÚNG MỘT chữ cái.
 *
 * Sửa một phía là lệch hai phía ⇒ sửa `kb_cell_coords.py` thì sửa cả file này.
 */

/**
 * Ranh giới "ký tự chữ/số" theo UNICODE, không phải `\b` của JS.
 *
 * `\b` trong JS chỉ biết `[A-Za-z0-9_]`, nên "mãdòng 5" sẽ bị coi là có ranh giới
 * trước `dòng` và bị cắt — còn Python (`re` trên `str`) thấy `ã` là ký tự chữ nên
 * KHÔNG cắt. Dùng lookaround với `\p{L}`/`\p{N}` (cờ `u`) để hai phía khớp nhau.
 */
const NOT_WORD_BEFORE = "(?<![\\p{L}\\p{N}_])";
const NOT_WORD_AFTER = "(?![\\p{L}\\p{N}_])";

/** MỘT địa chỉ ô — mirror `kb_cell_coords._ADDRESS`. */
const ADDRESS = `(?:dòng\\s*\\d{1,6}|cột\\s*[A-Za-z]${NOT_WORD_AFTER}|sheet\\s*\\d{1,3})`; // i18n-ignore: regex khớp toạ độ ô trong dữ liệu (mirror kb_cell_coords), không phải chữ hiển thị

/**
 * Một địa chỉ ô kèm giới từ dẫn vào nó ("ở dòng 4", "tại cột A") — mirror
 * `kb_cell_coords.CELL_COORD_RE`. Giới từ bị bỏ CÙNG địa chỉ, vì FE không có gì
 * để đặt tên thay thế. Một chuỗi ("cột A, dòng 2") là MỘT match.
 *
 * Hai bản: bản không cờ `g` để `test()` (regex có `g` giữ `lastIndex` nên
 * `test()` cùng một regex hai lần sẽ trả kết quả KHÁC nhau — bẫy kinh điển), và
 * bản có `g` để `replace()` mọi lần xuất hiện.
 */
const CELL_COORD_SOURCE =
  `(?:${NOT_WORD_BEFORE}(?:ở|tại|trong|theo|xem)\\s+)?` // i18n-ignore: regex dữ liệu (giới từ tiếng Việt)
  + `${NOT_WORD_BEFORE}${ADDRESS}(?:\\s*(?:,|và|&)?\\s*${ADDRESS})*`; // i18n-ignore: regex khớp toạ độ ô trong dữ liệu (mirror kb_cell_coords), không phải chữ hiển thị

export const CELL_COORD_RE = new RegExp(CELL_COORD_SOURCE, "iu");
const CELL_COORD_RE_ALL = new RegExp(CELL_COORD_SOURCE, "giu");

/**
 * Rác mà việc xoá có thể tạo ra — mirror `kb_cell_coords._TIDY` + `_LABEL_TIDY`,
 * ÁP DỤNG ĐÚNG THỨ TỰ. Mỗi dòng chỉ dọn khoảng trắng / dấu câu, không bao giờ
 * đổi nội dung.
 */
const TIDY: readonly [RegExp, string][] = [
  [/\(\s*\)/g, ""],
  [/\[\s*\]/g, ""],
  [/\s+([,.;:!?)\]])/g, "$1"],
  [/([([])\s+/g, "$1"],
  [/(,\s*){2,}/g, ", "],
  // Trước nó chỉ có khoảng trắng ⇒ là rác, không phải dấu câu của một từ: "2. …"
  // và dấu hai chấm sau một chữ đều có ký tự không-trắng ở trước nên không bị đụng.
  [/(?<!\S)[.,;:!?]+(?=\s|$)/gm, ""],
  [/^[\s,;:]+/gm, ""],
  [/[ \t]{2,}/g, " "],
  [/[ \t]+\n/g, "\n"],
  [/\n{3,}/g, "\n\n"],
  // Rác riêng của NHÃN / thang mục: dấu phân cách còn treo ("Bảng phí · " sau khi
  // bỏ "dòng 154"). Chuỗi chỉ để hiển thị, nên cắt dấu mồ côi là xong.
  [/\s*[·›|/\-–]\s*$/g, ""],
  [/^\s*[·›|/\-–]\s*/g, ""],
  [/\s*([·›])\s*(?=[·›])/g, ""],
];

/** Có địa chỉ ô trong `text` không? Mirror `kb_cell_coords.has_cell_coords`. */
export function hasCellCoords(text: string | null | undefined): boolean {
  return CELL_COORD_RE.test(text || "");
}

/**
 * `text` sau khi BỎ mọi toạ độ ô — dùng cho nhãn, thang mục và đoạn trích.
 *
 * Mirror `kb_cell_coords.without_coords`: thuần, idempotent, và một lá chỉ có
 * đúng địa chỉ (`"dòng 12"`) trở thành `""` — rỗng, chứ không bao giờ là một tên
 * bịa ra. Chỗ hiển thị phải tự xử lý `""` (ẩn dòng đó đi).
 */
export function withoutCellCoords(text: string | null | undefined): string {
  const source = text || "";
  if (!CELL_COORD_RE.test(source)) return source;
  let out = source.replace(CELL_COORD_RE_ALL, "");
  for (const [pattern, replacement] of TIDY) out = out.replace(pattern, replacement);
  return out.trim();
}
