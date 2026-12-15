/**
 * Model THUẦN của "Đăng ký Oshin số" (spec work-intake T-15, R-5/R-15) — port nguyên luật của prototype đã khoá
 * `docs/prototypes/work-intake.html` cho những gì FE tự vẽ khi người dùng đang gõ: giờ/tháng (P:395), 9 mục của
 * rail (`NEED_ALL` + `has`, P:290, P:396), sơ đồ luồng (`FS` P:428 + `drawFlow` P:375-385), nhãn nguồn của câu
 * hỏi (bảng tất định của spec §Design "Hợp đồng câu hỏi").
 *
 * KHÔNG có ở đây (decisions-s2 D8): phiếu 6 RÕ. Phép chiếu 6 RÕ chỉ sống ở BE `work_intake/six_ro.py::project`;
 * FE vẽ đúng `six_ro` server trả (+ ô đang gõ chưa lưu). Sơ đồ luồng là phần chỉ-để-xem nên ở FE.
 *
 * Luật nào cũng có một bản phía server để so (BE `story.checklist`, `six_ro.answer_text`, `six_ro.result_name`):
 * khoá 9 mục là `WORK_INTAKE_CHECKLIST_KEYS` (D3), câu trả lời "Khác" là phương án CUỐI của câu `allow_other`
 * (D9), tên kết quả là `have_after` của bước cuối có chữ, nếu không thì "Kết quả" (D7).
 *
 * Không có chữ hiển thị ở đây: chữ đi qua `IntakeCopy` do component dựng bằng `t()` (`workIntakeCopy.ts`).
 */
import {
  WORK_INTAKE_CHECKLIST_KEYS, type AskBackQuestion, type DuplicateCheck, type SixRoField, type WorkIntakeAnswer,
  type WorkIntakeAttachment, type WorkIntakeAttachmentRole, type WorkIntakeChecklistKey, type WorkIntakeDuplicateAck,
  type WorkIntakeStatus, type WorkIntakeStoryBody, type WorkIntakeStoryStep, type WorkIntakeVolumePer,
  type WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";

/** Ngày làm việc / tuần / tháng quy về tháng (R-5: day 26, week 4, month 1; BE `story.PER`). */
export const PER_MONTH: Readonly<Record<WorkIntakeVolumePer, number>> = { day: 26, week: 4, month: 1 };

/** Id nơi làm "Khác" (D2): tên gõ tay thay nhãn nơi làm. */
export const WHERE_OTHER = "other";
/** Id nơi làm "Hệ thống nội bộ": nhãn đổi theo chế độ (`mode.sys`, P:302-305). */
export const WHERE_INTERNAL = "internal_system";

/** Câu chung về tệp: phương án cuối mở bộ chọn bước thiếu tệp (prototype `qSrc.pick`, P:292). */
export const BANK_FILES_ID = "bank.files";
/** Câu chung "đơn vị khác có làm giống không": nhãn nguồn cố định "Để xếp ưu tiên" (P:297). */
export const BANK_SCALE_ID = "bank.scale";

/** Tệp tối thiểu model cần (khớp `WorkIntakeAttachment`). */
export type IntakeFile = Pick<WorkIntakeAttachment, "file_name" | "role" | "step_key">;

/** Câu trả lời theo `question_id`. */
export type IntakeAnswers = Readonly<Record<string, WorkIntakeAnswer | undefined>>;

/** Mọi thứ model đọc — đúng state của reducer, không hơn. */
export interface IntakeModelInput {
  mode: WorkIntakeWorkplaceMode;
  title: string;
  story: WorkIntakeStoryBody;
  files: readonly IntakeFile[];
  questions: readonly AskBackQuestion[];
  answers: IntakeAnswers;
}

/** Chữ model cần — component dựng bằng `t()` (`workIntakeCopy.ts`). */
export interface IntakeCopy {
  /** Nhãn gốc của nơi làm (không đổi theo chế độ — sơ đồ dùng nhãn gốc như `W()`, P:416). */
  whereLabel(where: string): string;
  /** "Kết quả" (D7). */
  defaultResult: string;
  flow: {
    /** "Chờ xác nhận". */ waitConfirm: string;
    /** "Chờ xác nhận cách lấy". */ waitHow: string;
    /** "gửi {to}". */ sendTo(to: string): string;
    /** "chờ xác nhận người duyệt". */ waitReviewer: string;
  };
}

const text = (value: string | null | undefined): string => (value ?? "").trim();

// ---- giờ/tháng ----------------------------------------------------------------------------------------

/** Giờ mỗi tháng chưa làm tròn: `n × phút × {26|4|1} / 60` (P:395; thiếu số ⇒ 0). */
export function hours(volume: WorkIntakeStoryBody["volume"]): number {
  return ((volume.n ?? 0) * (PER_MONTH[volume.per ?? "month"] ?? 1) * (volume.minutes ?? 0)) / 60;
}

/** Làm tròn như prototype: ≥10 hoặc số nguyên ⇒ số nguyên, còn lại 1 chữ thập phân; dấu thập phân theo `intlTag`. */
export function formatHours(value: number, intlTag: string): string {
  const whole = value >= 10 || value % 1 === 0;
  const shown = whole ? Math.round(value) : Number(value.toFixed(1));
  return new Intl.NumberFormat(intlTag, {
    useGrouping: false, minimumFractionDigits: whole ? 0 : 1, maximumFractionDigits: whole ? 0 : 1,
  }).format(shown);
}

// ---- tệp + bước ---------------------------------------------------------------------------------------

/** Tên tệp (bỏ trùng theo tên, giữ thứ tự) của một vai trò; `stepKey` cho trước ⇒ chỉ bước đó (`allf`, P:325). */
export function fileNames(files: readonly IntakeFile[], role: WorkIntakeAttachmentRole, stepKey?: string): string[] {
  const names = files
    .filter((f) => f.role === role && (stepKey === undefined || f.step_key === stepKey))
    .map((f) => f.file_name);
  return [...new Set(names)];
}

/** Thao tác có chữ của một bước (P:402). */
export const stepActions = (step: WorkIntakeStoryStep): string[] => step.actions.map((a) => a.trim()).filter(Boolean);

/** Bước "có nội dung" — được liệt kê ở bản đồ tệp / bộ chọn bước thiếu tệp (P:388, P:390). */
export function shownSteps(story: WorkIntakeStoryBody, files: readonly IntakeFile[]): WorkIntakeStoryStep[] {
  return story.steps.filter((s) => Boolean(s.where) || stepActions(s).length > 0
    || files.some((f) => f.step_key === s.key && (f.role === "input" || f.role === "result")));
}

/** Tên kết quả của cả việc (D7, BE `six_ro.result_name`): `have_after` của bước cuối có chữ, nếu không thì mặc định. */
export function resultName(story: WorkIntakeStoryBody, fallback: string): string {
  return [...story.steps].reverse().map((s) => text(s.have_after)).find(Boolean) ?? fallback;
}

// ---- 9 mục cần có trước khi gửi (BE `story.checklist`, D3) --------------------------------------------

export interface NeedItem {
  key: WorkIntakeChecklistKey;
  done: boolean;
}

function needDone(key: WorkIntakeChecklistKey, input: IntakeModelInput): boolean {
  const { story } = input;
  switch (key) {
    case "title": return text(input.title) !== "";
    case "steps": return story.steps.some((s) => Boolean(s.where) && stepActions(s).length > 0);
    case "input_files": return fileNames(input.files, "input").length > 0;
    case "volume_count": return Boolean(story.volume.n);
    case "volume_minutes": return Boolean(story.volume.minutes);
    case "run_mode": return story.run_mode.kind !== null;
    case "recipient": return text(story.recipient) !== "";
    case "pic": return text(story.pic_name) !== "";
    case "go_live": return text(story.go_live.date) !== "";
  }
}

/** Danh sách mục của rail theo chế độ (P:396): ngày cần chạy chỉ có ở văn phòng. */
export function needItems(input: IntakeModelInput): NeedItem[] {
  return WORK_INTAKE_CHECKLIST_KEYS
    .filter((key) => input.mode === "office" || key !== "go_live")
    .map((key) => ({ key, done: needDone(key, input) }));
}

// ---- câu trả lời (BE `six_ro.answer_text`) ------------------------------------------------------------

/** Phương án mở ô chữ của câu (D9): phương án CUỐI khi `allow_other`, không có thì `null`. */
export const openOption = (q: AskBackQuestion): string | null => (q.allow_other ? (q.options.at(-1) ?? null) : null);

/** Câu đã được trả lời (đã chọn một phương án, hoặc có chữ "Khác"). */
export function isAnswered(answer: WorkIntakeAnswer | undefined): boolean {
  return answer !== undefined && (answer.choice != null || text(answer.other_text) !== "");
}

/** Giá trị của câu trả lời: chữ gõ ở phương án mở thắng phương án (`aval`, P:394). */
export function answerValue(q: AskBackQuestion, answer: WorkIntakeAnswer | undefined): string {
  if (!answer) return "";
  const choice = text(answer.choice);
  const other = text(answer.other_text);
  if (q.allow_other && other && (!choice || choice === openOption(q))) return other;
  return choice;
}

/** Nhãn nguồn của thẻ câu hỏi — bảng tất định (spec §Design "Hợp đồng câu hỏi"; chữ do component dịch). */
export type SourceLabelKind = "scale" | "missing" | "file" | "story" | "story_table" | "story_image";

const TABLE_EXT = new Set(["csv", "xls", "xlsx"]);
const IMAGE_EXT = new Set(["png", "jpg", "jpeg", "gif", "webp", "heic"]);

export function sourceLabelKind(q: AskBackQuestion): SourceLabelKind {
  if (q.question_id === BANK_SCALE_ID) return "scale";
  if (q.from !== "story") return q.from;
  const ext = (text(q.file_ref).split(".").pop() ?? "").toLowerCase();
  if (!q.file_ref) return "story";
  if (TABLE_EXT.has(ext)) return "story_table";
  if (IMAGE_EXT.has(ext)) return "story_image";
  return "story";
}

// ---- phiếu 6 RÕ: chỉ luật nút xác nhận (dữ liệu là của server) ----------------------------------------

/** Ô bắt buộc còn trống (rail "Còn thiếu", nút xác nhận tắt — cùng luật cổng (1b) của BE). */
export const sixClearMissing = (fields: readonly SixRoField[]): SixRoField[] =>
  fields.filter((f) => f.required && f.value.trim() === "");

/** Trạng thái người gửi còn sửa phiếu (BE: PUT /story nhận draft/asking/need_info; OQ-15). */
export const SUBMITTER_EDITABLE: readonly WorkIntakeStatus[] = ["draft", "asking", "need_info"];

/**
 * Trạng thái TRƯỚC lần gửi đầu (BE `work_intake.PRE_SUBMIT`, D30): chỉ ở đây mới đổi chế độ nơi làm và "Gộp vào
 * phiếu này" (`merge_into`). Trong `need_info` người gửi vẫn sửa lời kể / tệp nhưng hai cửa này tắt — một tập cho
 * mọi control, không luật riêng từng nút.
 */
export const PRE_SUBMIT: readonly WorkIntakeStatus[] = ["draft", "asking"];

/**
 * Trạng thái server nhận câu trả lời hỏi lại + ô sửa 6 RÕ (BE `lifecycle.SENDABLE`): ngoài tập này server chưa giữ
 * phần đó nên phía khách không có gì để lưu (`draft` ⇒ PUT /answers trả 409, #3237).
 */
export const SENDABLE: readonly WorkIntakeStatus[] = ["asking", "need_info"];

/** Phiếu chưa gửi lần nào: phiếu mới chưa có trên server (`null`) hoặc trạng thái trong `PRE_SUBMIT`. */
export const isPreSubmit = (status: WorkIntakeStatus | null): boolean => status === null || PRE_SUBMIT.includes(status);

/**
 * Ứng viên quy trình ⇒ đường mở quy trình (`/workflows/:id`, App.tsx). `ref` theo hợp đồng
 * `DuplicateCandidate.ref` = `workflow:<tenant_id>/<workflow_id>`; ref khác dạng ⇒ `null` (không đoán đường).
 */
export function workflowRefPath(ref: string | null | undefined): string | null {
  const m = /^workflow:[^/]+\/(.+)$/.exec(ref ?? "");
  return m ? `/workflows/${encodeURIComponent(m[1]!)}` : null;
}

/**
 * Thẻ trùng còn chờ trả lời (R-15): chưa có lần kiểm, hoặc lần kiểm có ứng viên / chưa kiểm được mà chưa có
 * ack cho ĐÚNG `check_id` đó. `ok` + `none` ⇒ không chờ.
 */
export function duplicateAckPending(check: DuplicateCheck | null, ack: WorkIntakeDuplicateAck | null): boolean {
  if (check === null) return true;
  if (check.status === "ok" && check.level === "none") return false;
  return ack === null || ack.check_id !== check.check_id;
}

// ---- sơ đồ luồng --------------------------------------------------------------------------------------

export interface FlowItem {
  a: string;
  b: string;
  wait: boolean;
}

export interface FlowModel {
  src: FlowItem[];
  proc: FlowItem[];
  out: FlowItem;
}

const firstOfGroup = (input: IntakeModelInput, group: "get" | "out") => input.questions.find((q) => q.group === group);

/** `FS` của prototype (P:428): nguồn = tệp mẫu; xử lý = câu nhóm `do`; kết quả = người nhận + người duyệt. */
export function buildFlowModel(input: IntakeModelInput, copy: IntakeCopy): FlowModel {
  const get = firstOfGroup(input, "get");
  const review = firstOfGroup(input, "out");
  const answer = (q: AskBackQuestion) => input.answers[q.question_id];
  const how = get
    ? answerValue(get, answer(get)) || copy.flow.waitHow
    : [...new Set(input.story.steps.map((s) => s.where).filter((w) => w !== null))].map(copy.whereLabel).join(", ");
  const getWait = get !== undefined && !isAnswered(answer(get));
  const to = text(input.story.recipient);
  return {
    src: fileNames(input.files, "input").map((name) => ({ a: name, b: how, wait: getWait })),
    proc: input.questions.filter((q) => q.group === "do").map((q) => ({
      a: q.node_label, b: answerValue(q, answer(q)) || copy.flow.waitConfirm, wait: !isAnswered(answer(q)),
    })),
    out: {
      a: resultName(input.story, copy.defaultResult),
      b: [to && copy.flow.sendTo(to), review && (answerValue(review, answer(review)) || copy.flow.waitReviewer)]
        .filter(Boolean).join(" · "),
      wait: review !== undefined && !isAnswered(answer(review)),
    },
  };
}

/** Một node đã đặt chỗ. `tagged` = node đầu của làn, mang nhãn "Lấy dữ liệu" / "Xử lý" / "Trả kết quả". */
export interface FlowNodeData extends FlowItem {
  kind: "src" | "do" | "out";
  tagged: boolean;
}

/** Ước chiều cao node theo số ký tự (P:374): đệm 20, nhãn 17, dòng chính 7,6px/18, dòng phụ 6,8px/16. */
export function estH(d: { tagged: boolean; a: string; b: string }, width: number): number {
  const cw = width - 28;
  const lines = (t: string, px: number) => (t ? Math.max(1, Math.ceil((t.length * px) / cw)) : 0);
  return 20 + (d.tagged ? 17 : 0) + lines(d.a, 7.6) * 18 + lines(d.b, 6.8) * 16;
}

export const FLOW_WIDTH = 300;
export const FLOW_GAP = 12;
export const FLOW_GAP_Y = 40;

export interface FlowLayout {
  nodes: { id: string; x: number; y: number; width: number; data: FlowNodeData }[];
  edges: { id: string; source: string; target: string; wait: boolean }[];
  /** Chiều cao khung (px). */
  height: number;
}

/**
 * Bố cục tất định (`drawFlow`, P:375-385): nhiều nguồn ⇒ 2 cột; xử lý xếp dọc cách 28, giữa làn cách 40;
 * cạnh chờ khi một đầu đang chờ. Không có tệp ⇒ một node nguồn chờ `noFileLabel`.
 */
export function layoutFlow(model: FlowModel, noFileLabel: string): FlowLayout {
  const W = FLOW_WIDTH, G = FLOW_GAP, GY = FLOW_GAP_Y;
  const nodes: FlowLayout["nodes"] = [];
  const src = model.src.length ? model.src : [{ a: noFileLabel, b: "", wait: true }];
  const cols = src.length > 1 ? 2 : 1;
  const fw = cols > 1 ? (W - G) / 2 : W;
  let y = 0;
  for (let r = 0; r < src.length; r += cols) {
    let rh = 0;
    src.slice(r, r + cols).forEach((s, c) => {
      const data: FlowNodeData = { ...s, kind: "src", tagged: r + c === 0 };
      nodes.push({ id: `s${r + c}`, x: c * (fw + G), y, width: fw, data });
      rh = Math.max(rh, estH(data, fw));
    });
    y += rh + G;
  }
  y += GY - G;
  model.proc.forEach((p, i) => {
    const data: FlowNodeData = { ...p, kind: "do", tagged: i === 0 };
    nodes.push({ id: `p${i}`, x: 0, y, width: W, data });
    y += estH(data, W) + (i + 1 < model.proc.length ? 28 : GY);
  });
  const out: FlowNodeData = { ...model.out, kind: "out", tagged: true };
  nodes.push({ id: "o", x: 0, y, width: W, data: out });
  y += estH(out, W);
  const wait = new Map(nodes.map((n) => [n.id, n.data.wait]));
  const edges: FlowLayout["edges"] = [];
  const edge = (a: string, b: string) => edges.push({ id: `${a}>${b}`, source: a, target: b, wait: !!(wait.get(a) || wait.get(b)) });
  const first = model.proc.length ? "p0" : "o";
  src.forEach((_, i) => edge(`s${i}`, first));
  model.proc.forEach((_, i) => edge(`p${i}`, i + 1 < model.proc.length ? `p${i + 1}` : "o"));
  return { nodes, edges, height: Math.round(y + 28) };
}

/** Lề `fitView` của prototype (`fitViewOptions: { padding: .05 }`, P:384). */
export const FLOW_FIT_PADDING = 0.05;

/**
 * Khung nhìn ban đầu của sơ đồ — đúng phép tính `fitView` của reactflow 11.11.4 mà prototype dùng
 * (`getTransformForBounds`: zoom = min(w / (bw·(1+p)), h / (bh·(1+p))) kẹp [min, max], tâm khung = tâm bounds).
 * `@xyflow/react` 13 hiểu `padding` số là PIXEL (`parsePadding` ⇒ `Math.floor(0.05)` = 0) nên cùng props cho zoom
 * khác ở khung hẹp (D33: 390px ⇒ 0.996825 so với 1). Thuần, tất định; bounds là kích thước node đã đo.
 */
export function fitViewportV11(
  bounds: { x: number; y: number; width: number; height: number }, width: number, height: number,
  minZoom: number, maxZoom: number, padding: number = FLOW_FIT_PADDING,
): { x: number; y: number; zoom: number } {
  const zoom = Math.min(width / (bounds.width * (1 + padding)), height / (bounds.height * (1 + padding)));
  const clamped = Math.min(Math.max(zoom, minZoom), maxZoom);
  return {
    x: width / 2 - (bounds.x + bounds.width / 2) * clamped,
    y: height / 2 - (bounds.y + bounds.height / 2) * clamped,
    zoom: clamped,
  };
}
