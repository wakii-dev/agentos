/**
 * Dòng chi tiết của một sự kiện nhật ký (#1690) — MỘT chỗ biến `payload` (JSON tự do do
 * backend ghi) thành thứ người đọc hiểu được, dùng chung cho `/audit` và `/runs/:id/audit`
 * (cả hai render `AuditTimeline`).
 *
 * Quy tắc:
 *  • khoá có nhãn người đọc (`KEY_LABELS`), khoá lạ → mã làm đẹp (`prettifyCode`), không ném;
 *  • giá trị: `null`/rỗng bỏ, `true/false` → Có/Không, trạng thái/loại bước qua `enumLabel`;
 *  • id, vân tay, mã băm, object/mảng KHÔNG nằm trong dòng đọc mà đi vào danh sách "kỹ thuật"
 *    (hiện sau mục "Chi tiết kỹ thuật" mở rộng);
 *  • thông điệp ngoại lệ Python thô (`PermissionError: …`, `Traceback`) KHÔNG in cho người dùng:
 *    dòng đọc chỉ có câu trung tính theo loại lỗi, bản gốc + tên lớp lỗi (mã tham chiếu) nằm ở
 *    phần kỹ thuật. Câu tiếng Việt do backend soạn cho người dùng (có chữ có dấu) giữ nguyên
 *    như `readableRunMessage`.
 */
import { readableRunMessage } from "@/lib/labels";
import { enumLabel } from "@/lib/enumLabel";
import { t } from "@/lib/i18n";
import { roleLabel } from "@/lib/roleLabels";
import { KEY_LABELS, PAYLOAD_MSG, STATUS_LABELS, STEP_TYPE_LABELS } from "@/lib/auditPayloadLabels";
import { amendedSentence } from "@/lib/auditPayloadAmended";

/** Khoá chỉ phục vụ truy vết / trạng thái nội bộ, không hiện cho người đọc (kể cả ở phần kỹ thuật). */
const PAYLOAD_NOISE_KEYS = new Set(["__type", "request_id", "client_ip", "user_agent", "trace_id", "narrative_status"]);

/**
 * Hai vai của một lệnh ghi (spec approver-executor-split R-4): người duyệt và tài khoản thực hiện
 * luôn đứng đầu dòng đọc, không bị đẩy xuống "Chi tiết kỹ thuật" bởi giới hạn `maxFacts`.
 */
const FIRST_KEYS = ["approved_by", "acting_as"];

function keyRank(key: string): number {
  const i = FIRST_KEYS.indexOf(key);
  return i < 0 ? FIRST_KEYS.length : i;
}

/** Khoá là định danh / vân tay / mã băm: có ích để truy vết, vô nghĩa với người đọc. */
const TECHNICAL_KEY = /(^|_)(id|ids|uuid|fingerprint|hash|digest|sha\d*|etag|checksum)$/i;

/** Tiền tố tên lớp ngoại lệ Python (`PermissionError:`, `builtins.KeyError:`), hoặc dấu vết ngăn xếp. */
const PY_ERROR = /^\s*(?:Traceback \(most recent call last\):?|(?:[A-Za-z_]\w*\.)*([A-Za-z_]\w*(?:Error|Exception|Warning|Exit))\b:?)/;
/** Chữ có dấu tiếng Việt ⇒ câu backend soạn cho người dùng, không phải thông điệp ngoại lệ thô. */
const VIETNAMESE = /[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]/i;

export interface PayloadFact {
  key: string;
  label: string;
  /** Giá trị cho người đọc (rỗng với mục kỹ thuật thuần). */
  value: string;
  /** Giá trị gốc dạng chuỗi — cho tooltip / phần kỹ thuật. */
  raw: string;
}

export interface PayloadView {
  /** Câu đọc được (thông điệp lỗi / lý do); `""` nếu không có. */
  sentence: string;
  /** Tooltip của `sentence` khi nó thay một lỗi thô; `""` nếu câu đã là nguyên văn. */
  sentenceRaw: string;
  /** Cặp "nhãn: giá trị" cho người đọc. */
  facts: PayloadFact[];
  /** Mọi thứ còn lại (id, vân tay, object, lỗi thô, cặp vượt giới hạn) — sau "Chi tiết kỹ thuật". */
  technical: PayloadFact[];
}

/** Thông điệp ngoại lệ Python thô → tên lớp lỗi; `null` nếu là câu bình thường. */
export function rawErrorClass(text: string): string | null {
  const m = PY_ERROR.exec(text);
  if (!m) return null;
  const rest = text.slice(m[0].length);
  if (VIETNAMESE.test(rest)) return null;
  return m[1] ?? "Traceback";
}

/** Câu trung tính theo loại lỗi (không lộ tên lớp, đường dẫn, id nội bộ). */
function neutralErrorSentence(errorClass: string): string {
  if (/^Permission/.test(errorClass)) return t(PAYLOAD_MSG.errPermission);
  if (/^(Timeout|TimedOut)/.test(errorClass)) return t(PAYLOAD_MSG.errTimeout);
  if (/^(Connection|Connect|Http|Network)/.test(errorClass)) return t(PAYLOAD_MSG.errConnection);
  return t(PAYLOAD_MSG.errGeneric);
}

function rawValue(v: unknown): string {
  if (v !== null && typeof v === "object") return JSON.stringify(v);
  return String(v);
}

function keyLabel(key: string): string {
  return enumLabel(KEY_LABELS, key, "KEY_LABELS");
}

function readableValue(key: string, v: unknown): string {
  if (typeof v === "boolean") return v ? t(PAYLOAD_MSG.yes) : t(PAYLOAD_MSG.no);
  if (typeof v === "string") {
    if (key === "status") return enumLabel(STATUS_LABELS, v, "STATUS_LABELS");
    if (key === "step_type") return enumLabel(STEP_TYPE_LABELS, v, "STEP_TYPE_LABELS");
    if (key === "role") return roleLabel(v); // mã vai trò → tên người đọc (như các màn khác, #1671); mã gốc ở tooltip
    return v;
  }
  return String(v);
}

/**
 * `payload` → {câu, cặp đọc được, cặp kỹ thuật}. `maxFacts` giới hạn số cặp ở dòng đọc; phần
 * vượt giới hạn chuyển sang mục kỹ thuật (không mất thông tin).
 */
export function describePayload(
  payload: Record<string, unknown> | null | undefined,
  maxFacts = 4,
  eventType?: string,
): PayloadView {
  const view: PayloadView = { sentence: "", sentenceRaw: "", facts: [], technical: [] };
  if (!payload || typeof payload !== "object") return view;
  // spec approval-card-prefill R-9: «Sửa dữ liệu khi duyệt» đọc được (ô sửa, số ô điền sẵn)
  if (eventType === "approval.amended") view.sentence = amendedSentence(payload) ?? "";

  const entries = Object.entries(payload).sort(([a], [b]) => keyRank(a) - keyRank(b)); // sort ổn định
  for (const [key, v] of entries) {
    if (PAYLOAD_NOISE_KEYS.has(key) || v === null || v === undefined || v === "") continue;
    const label = keyLabel(key);
    const raw = rawValue(v);

    if (typeof v === "string") {
      const errClass = rawErrorClass(v);
      if (errClass !== null) {
        const sentence = neutralErrorSentence(errClass);
        if (!view.sentence) {
          view.sentence = sentence;
          view.sentenceRaw = raw;
        } else {
          view.facts.push({ key, label, value: sentence, raw });
        }
        view.technical.push({ key, label, value: "", raw });
        view.technical.push({ key: t(PAYLOAD_MSG.errorCode), label: t(PAYLOAD_MSG.errorCode), value: "", raw: errClass });
        continue;
      }
      if (key === "error" && !view.sentence) {
        view.sentence = readableRunMessage(v);
        continue;
      }
    }

    if (TECHNICAL_KEY.test(key) || (v !== null && typeof v === "object")) {
      view.technical.push({ key, label, value: "", raw });
    } else {
      view.facts.push({ key, label, value: readableValue(key, v), raw });
    }
  }

  for (const extra of view.facts.splice(maxFacts)) view.technical.push({ ...extra, value: "" });
  return view;
}
