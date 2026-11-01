/**
 * Đoạn trích nguồn (`citation.snippet`) có thể chứa BẢNG markdown bị dồn thành một dòng
 * (`mức hỗ trợ: |Khoảng cách|Định mức| |---|---| |Trên 200km|400.000 đồng|`, #1705): nguyên văn từ tài liệu,
 * backend không dựng lại. Đây là chỗ DUY NHẤT biến nó thành các dòng đọc được — bỏ `|`, bỏ hàng `---`,
 * mỗi hàng bảng một dòng, các ô cách nhau bằng " · ". Văn bản không có bảng giữ nguyên (một dòng).
 *
 * Thuần và an toàn: không ném với đầu vào lạ; cấu trúc bảng không khớp thì vẫn không in `|`/`---`.
 */
const DASH_CELL = /^:?-{3,}:?$/;

export function snippetLines(text: string | null | undefined): string[] {
  const source = (text ?? "").trim();
  const first = source.indexOf("|");
  const last = source.lastIndexOf("|");
  if (first < 0 || last <= first) return source ? [source] : [];

  // Chuỗi "|---|---|" là dấu hiệu bảng; không có thì `|` chỉ là ký tự thường trong câu.
  const cells = source.slice(first, last + 1).split("|").map((c) => c.trim());
  cells.shift(); // phần trước `|` đầu tiên
  const sepAt = cells.findIndex((c) => DASH_CELL.test(c));
  if (sepAt < 0) return [source];

  const prefix = source.slice(0, first).trim();
  const suffix = source.slice(last + 1).trim();
  // Số cột = số ô gạch liên tiếp của hàng `---`. Mỗi hàng là N ô rồi 1 ô đệm rỗng (khoảng trắng giữa `| |`
  // hoặc xuống dòng giữa `|\n|`), nên bước nhảy là N + 1.
  let columns = 0;
  while (DASH_CELL.test(cells[sepAt + columns] ?? "")) columns += 1;
  // Header đứng ngay trước hàng `---`: căn lề để hàng đầu bắt đầu đúng ô (phần dư phía trước, nếu có, thành một hàng riêng).
  const offset = Math.max(0, (sepAt - columns - 1) % (columns + 1));
  const rows: string[][] = [];
  if (offset > 0) rows.push(cells.slice(0, offset));
  for (let i = offset; i < cells.length; i += columns + 1) rows.push(cells.slice(i, i + columns));

  const lines = rows
    .filter((row) => !row.every((c) => c === "" || DASH_CELL.test(c)))
    .map((row) => row.filter((c) => c !== "" && !DASH_CELL.test(c)).join(" · "))
    .filter(Boolean);
  return [prefix, ...lines, suffix].filter(Boolean);
}
