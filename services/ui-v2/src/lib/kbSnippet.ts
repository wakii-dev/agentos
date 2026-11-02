/**
 * Đoạn trích nguồn (`citation.snippet`) có thể chứa BẢNG markdown bị dồn thành một dòng
 * (`mức hỗ trợ: |Khoảng cách|Định mức| |---|---| |Trên 200km|400.000 đồng|`, #1705): nguyên văn từ tài liệu,
 * backend không dựng lại. Đây là chỗ DUY NHẤT biến nó thành các dòng đọc được.
 *
 * Đoạn trích là CỬA SỔ cắt từ tài liệu (`kb_citation_compact.snippet_for`, cắt ở khoảng trắng bất kỳ, đầu/đuôi
 * có `…`), nên cấu trúc bảng trong đó KHÔNG đáng tin nếu không tự chứng minh được. Hai lần vá từng ca trước
 * (cửa sổ bắt đầu giữa hàng tiêu đề, rồi giữa hàng `---`) đều mất ô âm thầm vì đoán số cột từ mẩu bị cắt.
 * Quy tắc hiện hành — chỉ dựng bảng khi ĐỦ BẰNG CHỨNG, còn lại trả NGUYÊN VĂN (fail-loud, không bỏ/ghép ô):
 *
 *   1. Số cột N lấy từ hàng `---` (các ô gạch liên tiếp) và hàng tiêu đề phải ĐỦ N ô ngay trước nó (cửa sổ
 *      bắt đầu giữa tiêu đề/hàng `---` ⇒ thiếu ô ⇒ không khớp).
 *   2. Toàn bộ phần bảng phải là các hàng N ô cách nhau đúng một ô đệm rỗng (`| |` hoặc xuống dòng) — ô đệm
 *      không rỗng nghĩa là lệch pha/có chữ lạ chen giữa (nhiều bảng, chữ xen) ⇒ không tin.
 *   3. Hàng cuối được phép bị cắt (đuôi cửa sổ): các ô đã đóng giữ nguyên vị trí, chữ đuôi ghép vào hàng đó.
 *   4. Hàng `---` không được là phần cuối bị cắt dở (còn chữ sau nó mà chưa có hàng dữ liệu nào).
 *
 * Đã dựng bảng thì mỗi ô giữ đúng cột: ô rỗng hiện "–" (không dồn các ô sau lên). Thuần và không ném với mọi
 * đầu vào; bất biến "không mất nội dung" được test bằng cách cắt cửa sổ ở MỌI vị trí (kbSnippet.test.ts).
 */
const DASH_CELL = /^:?-{3,}:?$/;
const EMPTY_CELL = "–";

export function snippetLines(text: string | null | undefined): string[] {
  const source = (text ?? "").trim();
  if (!source) return [];
  return parseTable(source) ?? [source];
}

/** Các dòng của bảng, hoặc `null` khi cấu trúc không chứng minh được (⇒ caller trả nguyên văn). */
function parseTable(source: string): string[] | null {
  const first = source.indexOf("|");
  const last = source.lastIndexOf("|");
  if (first < 0 || last <= first) return null;

  // `cells[i]` là ô thứ i sau `|` đầu tiên; phần tử cuối LUÔN là chữ sau `|` cuối (rỗng) chứ không phải ô thật.
  const cells = source.slice(first, last + 1).split("|").map((c) => c.trim());
  cells.shift(); // phần trước `|` đầu tiên (đã nằm trong `prefix`)
  const sepAt = cells.findIndex((c) => DASH_CELL.test(c));
  if (sepAt < 0) return null;
  let columns = 0;
  while (DASH_CELL.test(cells[sepAt + columns] ?? "")) columns += 1;
  const stride = columns + 1;

  // (1) tiêu đề đủ `columns` ô + 1 ô đệm đứng ngay trước hàng `---`; (2) ô đệm của mọi hàng đều rỗng;
  // (3) dư `cells.length % stride` = (số ô đã đóng của hàng cuối bị cắt) + 1, nên phải <= columns.
  if (sepAt !== stride) return null;
  for (let j = columns; j < cells.length; j += stride) if (cells[j] !== "") return null;
  const header = cells.slice(0, columns);
  if (header.some((c) => DASH_CELL.test(c))) return null;

  const prefix = source.slice(0, first).trim();
  const suffix = source.slice(last + 1).trim();
  // (4) Đuôi cửa sổ rơi ngay sau hàng `---` (chưa có hàng dữ liệu) mà còn chữ phía sau ⇒ chính hàng `---` có thể
  // đã bị cắt (`|---|-…`), `columns` đếm thiếu và một đầu cắt giữa tiêu đề vẫn "khớp" ⇒ không tin.
  if (cells.length - 1 === sepAt + columns && suffix !== "") return null;
  const rows: string[][] = [];
  for (let i = 0; i < cells.length; i += stride) rows.push(cells.slice(i, Math.min(i + columns, cells.length - 1)));
  rows.splice(1, 1); // hàng `---` (đã chứng minh ở trên)

  // Hàng cuối bị cắt giữa chừng (`|3|4` ⇒ `3` đã đóng, `4` nằm sau `|` cuối): ghép chữ đuôi vào đúng hàng đó.
  const cut = cells.length % stride !== 0;
  const tail = rows[rows.length - 1];
  const joinTail = cut && suffix !== "" && tail !== undefined && tail.length > 0;
  const lines = rows
    .map((row, n) => (joinTail && n === rows.length - 1 ? [...row, suffix] : row))
    .filter((row) => row.some((c) => c !== ""))
    .map((row) => row.map((c) => c || EMPTY_CELL).join(" · "));
  // Chữ trước bảng chỉ gồm dấu cắt `…` thì bỏ (tiêu đề đã đủ nên chỗ cắt không còn ý nghĩa); chữ sau bảng giữ
  // nguyên kể cả `…` (báo còn hàng bị cắt).
  return [prefix === "…" ? "" : prefix, ...lines, joinTail ? "" : suffix].filter(Boolean);
}
