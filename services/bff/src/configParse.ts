/**
 * Mảnh ghép chung của `config.ts` — parser cho **kiểu vô danh** (boolean, số
 * giây, URL tuyệt đối, danh sách origin) + lớp lỗi gom vấn đề.
 *
 * Vì sao tách khỏi `config.ts`: file đó đã vượt ngân sách 500 LOC (rules §6.2)
 * và phần vượt đúng là những hàm **không biết gì về AgentOS** — chúng chỉ biết
 * "chuỗi này có phải boolean không". Tách theo đúng đường nối đó, không phải
 * cắt bừa cho đủ số dòng.
 *
 * ⚠️ Module này KHÔNG đọc `process.env` (eslint chặn — chỉ `src/config.ts`
 * được). Mọi hàm ở đây nhận giá trị đã đọc sẵn qua tham số.
 *
 * Giao kèo chung của mọi parser: **không ném**. Chúng đẩy mô tả lỗi vào
 * `problems` rồi trả fallback, để `loadConfig` báo MỘT lần với TẤT CẢ vấn đề.
 * Và thông điệp lỗi chỉ chứa **tên biến**, không bao giờ giá trị (rules §9).
 */

/** Lỗi cấu hình — gom TẤT CẢ vấn đề, không dừng ở cái đầu tiên. */
export class BffConfigError extends Error {
  readonly problems: readonly string[];

  constructor(problems: readonly string[]) {
    super(
      `Cấu hình AGENTOS_BFF_* không hợp lệ:\n${problems.map((p) => `  - ${p}`).join('\n')}`,
    );
    this.name = 'BffConfigError';
    this.problems = problems;
  }
}

export type EnvSource = Readonly<Record<string, string | undefined>>;

/** Đọc một biến: trim, và coi chuỗi rỗng như "không đặt". */
export function read(source: EnvSource, name: string): string | undefined {
  const raw = source[name];
  if (raw === undefined) return undefined;
  const trimmed = raw.trim();
  return trimmed === '' ? undefined : trimmed;
}

export function parseBoolean(
  raw: string | undefined,
  name: string,
  fallback: boolean,
  problems: string[],
): boolean {
  if (raw === undefined) return fallback;
  const lowered = raw.toLowerCase();
  if (['1', 'true', 'yes', 'on'].includes(lowered)) return true;
  if (['0', 'false', 'no', 'off'].includes(lowered)) return false;
  problems.push(`${name} phải là true|false (hoặc 1|0)`);
  return fallback;
}

export function parsePositiveInt(
  raw: string | undefined,
  name: string,
  fallback: number,
  problems: string[],
): number {
  if (raw === undefined) return fallback;
  if (!/^[0-9]{1,9}$/.test(raw)) {
    problems.push(`${name} phải là số nguyên dương (giây)`);
    return fallback;
  }
  const value = Number.parseInt(raw, 10);
  if (value < 1) {
    problems.push(`${name} phải là số nguyên dương (giây)`);
    return fallback;
  }
  return value;
}

/** Danh sách origin, phân tách bằng dấu phẩy. Mỗi phần tử phải là origin đúng dạng. */
export function parseAllowedOrigins(raw: string | undefined, problems: string[]): readonly string[] {
  if (raw === undefined) return [];
  const out: string[] = [];
  for (const part of raw.split(',')) {
    const candidate = part.trim();
    if (candidate === '') continue;
    let parsed: URL;
    try {
      parsed = new URL(candidate);
    } catch {
      problems.push(
        `AGENTOS_BFF_ALLOWED_ORIGINS chứa origin không hợp lệ (cần dạng https://host[:port])`,
      );
      continue;
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      problems.push('AGENTOS_BFF_ALLOWED_ORIGINS chỉ nhận scheme http hoặc https');
      continue;
    }
    out.push(parsed.origin);
  }
  return out;
}

export function parseAbsoluteUrl(
  raw: string | undefined,
  name: string,
  problems: string[],
): string | undefined {
  if (raw === undefined) return undefined;
  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    problems.push(`${name} phải là URL tuyệt đối (http:// hoặc https://)`);
    return undefined;
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    problems.push(`${name} phải dùng scheme http hoặc https`);
    return undefined;
  }
  return parsed.toString().replace(/\/+$/, '');
}

/**
 * Hậu tố tên miền cho thuộc tính `Domain` của cookie dùng chung giữa các host con
 * (vd `.frt.vn`): bắt đầu bằng `.`, chữ thường, ≥ 2 nhãn. Không có `.` đầu = cookie chỉ
 * về đúng một host (sai ý đồ); chữ hoa / một nhãn (`.a`) = gần như chắc chắn gõ nhầm.
 */
const COOKIE_DOMAIN = /^\.[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$/;

export function parseCookieDomain(
  raw: string | undefined,
  name: string,
  problems: string[],
): string | undefined {
  if (raw === undefined) return undefined;
  if (COOKIE_DOMAIN.test(raw)) return raw;
  problems.push(`${name} phải là hậu tố tên miền chữ thường bắt đầu bằng "." (dạng: .example.com)`);
  return undefined;
}
