/**
 * work-intake T-15 — model thuần ↔ prototype đã khoá. ORACLE = chính mã JS của `docs/prototypes/work-intake.html`:
 * test chạy script prototype trên một DOM giả (không render), nạp từng ví dụ trong 10 ví dụ (`EX`), đặt câu trả
 * lời / biến thể, rồi đọc kết quả prototype (rail 9 mục, giờ/tháng, node + cạnh sơ đồ) và so với `workIntakeModel`
 * trên CÙNG dữ liệu đã chuyển sang shape thật (story + tệp theo bước + câu hỏi hợp đồng). Gỡ hay đổi bất kỳ luật
 * nào trong model ⇒ ít nhất một cặp lệch prototype ⇒ đỏ. Các test đơn lẻ phía dưới khoá những luật mà 10 ví dụ
 * không chạm tới.
 *
 * Phiếu 6 RÕ không còn ở FE (decisions-s2 D8: chỉ BE `six_ro.project` chiếu). Lệch có quyết định: tên kết quả
 * của node "Trả kết quả" là `have_after` của bước cuối (D7), prototype dùng `ex.out` riêng của ví dụ ⇒ oracle
 * đặt `ex.out` theo đúng luật D7 trước khi so (luật còn lại của node giữ nguyên).
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { getViewportForBounds } from "@xyflow/react";
import { describe, expect, it } from "vitest";
import {
  BANK_SCALE_ID, PRE_SUBMIT, SUBMITTER_EDITABLE, answerValue, buildFlowModel, duplicateAckPending, estH, formatHours, hours,
  fitViewportV11, isAnswered, isPreSubmit, layoutFlow,
  needItems, resultName, sixClearMissing, sourceLabelKind, type IntakeCopy, type IntakeFile, type IntakeModelInput,
} from "@/components/workIntake/workIntakeModel";
import type {
  AskBackQuestion, DuplicateCheck, SixRoField, WorkIntakeAnswer, WorkIntakeChecklistKey, WorkIntakeEmailMode,
  WorkIntakeRunKind, WorkIntakeStepWhere, WorkIntakeStoryBody, WorkIntakeVolumePer, WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";

// ---- prototype làm oracle -------------------------------------------------------------------------------

interface ProtoQ { k: string; g?: string; n?: string; o: string[]; x?: string }
interface ProtoStep { w?: string; n?: string; u?: string; m?: string; a?: string[]; fi?: string[]; fo?: string[]; o?: string }
interface ProtoV {
  title?: string; steps: ProtoStep[]; painpt?: string; freq?: string; unit?: string; mins?: string; run?: string;
  runat?: string; to?: string; pic?: string; teacher?: string; golive?: string; whydate?: string; fin?: string[]; fout?: string[];
}
interface ProtoEx { m?: string; out: string; v?: ProtoV; q: ProtoQ[] }
interface FakeEl { innerHTML: string; textContent: string; style: { height?: string } }
interface Proto {
  EX: ProtoEx[]; GENERIC: ProtoEx; setMode(id: string): void; load(e: ProtoEx): void; refresh(): void; roForm(): void;
  readonly v: ProtoV; readonly ex: ProtoEx; setAns(k: string, o: string): void; setOther(k: string, t: string): void;
}
interface ProtoFlow {
  nodes: { id: string; position: { x: number; y: number }; style: { width: number }; data: { k: string; tag: string; a: string; b: string; wait?: boolean } }[];
  edges: { id: string; source: string; target: string; animated: boolean }[];
  height: string;
}

function loadPrototype(): { proto: Proto; el: (id: string) => FakeEl; flow: () => ProtoFlow } {
  const html = readFileSync(join(process.cwd(), "..", "..", "docs/prototypes/work-intake.html"), "utf8");
  const script = /<script>\n([\s\S]*?)<\/script>/.exec(html)?.[1];
  if (!script) throw new Error("không thấy script của prototype");
  const expose = "globalThis.__wiProto={EX,GENERIC,setMode,load,refresh,roForm,get v(){return v},get ex(){return ex},"
    + "setAns(k,o){ans[k]=o},setOther(k,t){other[k]=t}};";
  const els = new Map<string, FakeEl>();
  const make = (): FakeEl => ({
    innerHTML: "", textContent: "", style: {},
    ...{ value: "", disabled: false, dataset: {}, classList: { toggle() {} }, setAttribute() {}, addEventListener() {}, focus() {} },
  });
  const el = (id: string): FakeEl => { if (!els.has(id)) els.set(id, make()); return els.get(id)!; };
  let last: ProtoFlow | null = null;
  const fakeWindow = {
    ReactFlow: { Position: {}, MarkerType: { ArrowClosed: "arrow" }, Handle: "Handle", ReactFlow: "ReactFlow", Background: "Background" },
    React: { createElement: (type: unknown, props: unknown) => ({ type, props }) },
    ReactDOM: {
      createRoot: (target: FakeEl) => ({
        render: (x: { props: Omit<ProtoFlow, "height"> }) => { last = { ...x.props, height: target.style.height ?? "" }; },
      }),
    },
  };
  const fakeDocument = { getElementById: el, querySelectorAll: () => [], querySelector: () => make() };
  new Function("document", "window", "scrollTo", script.replace(/\}\s*$/, `${expose}}`))(fakeDocument, fakeWindow, () => {});
  const proto = (globalThis as unknown as { __wiProto: Proto }).__wiProto;
  return { proto, el, flow: () => { if (!last) throw new Error("prototype chưa vẽ sơ đồ"); return last; } };
}

const P = loadPrototype();

// ---- chuyển dữ liệu prototype → shape thật ------------------------------------------------------------

const MODE_OF: Record<string, WorkIntakeWorkplaceMode> = { office: "office", fs: "fptshop", lc: "longchau" };
const PER_OF: Record<string, WorkIntakeVolumePer> = { "ngày": "day", "tuần": "week", "tháng": "month" };
const RUN_LABEL: Record<WorkIntakeRunKind, string> = {
  schedule: "Tự động theo lịch", on_new_data: "Tự động khi có dữ liệu mới", manual: "Tôi bấm chạy khi cần (thủ công)", other: "Khác",
};
const RUN_OF = Object.fromEntries(Object.entries(RUN_LABEL).map(([k, v]) => [v, k])) as Record<string, WorkIntakeRunKind>;
/** Câu chung của prototype → id bank của spec; câu riêng → id llm. */
const BANK_OF: Record<string, string> = { src: "bank.files", get: "bank.source", per: "bank.changes", exc: "bank.unknown", app: "bank.review", scale: BANK_SCALE_ID };

/** Nhãn nơi làm của prototype → id của hợp đồng (BE `story_schema.WHERE`, D2). */
const WHERE_ID: Record<string, WorkIntakeStepWhere> = {
  "Hệ thống nội bộ": "internal_system", "Trang web bên ngoài": "external_website", "File Excel": "excel_file",
  "File dùng chung (Google Sheet, OneDrive)": "shared_file", "Email": "email", "Báo cáo, dashboard": "report_dashboard",
  "Sàn TMĐT, mạng xã hội": "marketplace_social", "Ứng dụng trên điện thoại": "mobile_app", "Tài liệu PDF": "pdf_document",
  "Giấy, sổ tay": "paper_notebook", "Khác": "other",
};
const WHERE_LABEL = Object.fromEntries(Object.entries(WHERE_ID).map(([k, v]) => [v, k]));
const EMAIL_OF: Record<string, WorkIntakeEmailMode> = { "Chỉ gửi đi (1 chiều)": "one_way", "Gửi và nhận thư trả lời (2 chiều)": "two_way" };

const VI_COPY: IntakeCopy = {
  whereLabel: (w) => WHERE_LABEL[w] ?? w,
  defaultResult: "Kết quả",
  flow: { waitConfirm: "Chờ xác nhận", waitHow: "Chờ xác nhận cách lấy", sendTo: (t) => `gửi ${t}`, waitReviewer: "chờ xác nhận người duyệt" },
};
const NO_FILE = "Chưa có file";

const NEED_OF: Record<string, WorkIntakeChecklistKey> = {
  title: "title", steps: "steps", fin: "input_files", freq: "volume_count", mins: "volume_minutes", run: "run_mode", to: "recipient", pic: "pic", golive: "go_live",
};

const qid = (q: ProtoQ) => BANK_OF[q.k] ?? `llm.x.${q.k}`;
const num = (s: string | undefined): number | null => (s === undefined || s === "" ? null : Number(s));

function questionOf(q: ProtoQ): AskBackQuestion {
  return {
    question_id: qid(q), origin: q.k in BANK_OF ? "bank" : "llm", field: "output.steps", from: "story", text: "câu hỏi mẫu",
    options: q.o, allow_other: q.x !== undefined, group: (q.g ?? null) as AskBackQuestion["group"],
    node_label: q.n ?? "", kind: q.k === "src" ? "files" : "choice",
  };
}

/** Trạng thái prototype hiện tại → input của model (cùng dữ liệu, shape thật). */
function inputFromPrototype(mode: WorkIntakeWorkplaceMode, answers: Record<string, WorkIntakeAnswer>): IntakeModelInput {
  const v = P.proto.v;
  const files: IntakeFile[] = [];
  const story: WorkIntakeStoryBody = {
    steps: v.steps.map((s, j) => {
      for (const f of s.fi ?? []) files.push({ file_name: f, role: "input", step_key: `s${j}` });
      for (const f of s.fo ?? []) files.push({ file_name: f, role: "result", step_key: `s${j}` });
      return {
        key: `s${j}`, where: s.w ? (WHERE_ID[s.w] as WorkIntakeStepWhere) : null, system_name: s.n ?? "", access_link: s.u ?? "",
        email_mode: s.m ? EMAIL_OF[s.m]! : null, actions: s.a ?? [""], have_after: s.o ?? "",
      };
    }),
    pain: v.painpt ?? "",
    volume: { n: num(v.freq), per: PER_OF[v.unit ?? ""] ?? "month", minutes: num(v.mins) },
    run_mode: { kind: v.run ? RUN_OF[v.run]! : null, detail: v.runat ?? "" },
    go_live: { date: v.golive ?? "", why: v.whydate ?? "" },
    recipient: v.to ?? "", pic_name: v.pic ?? "", teacher_name: v.teacher ?? "", pii_attested: false, extra: "",
  };
  for (const f of v.fin ?? []) files.push({ file_name: f, role: "input", step_key: null });
  for (const f of v.fout ?? []) files.push({ file_name: f, role: "result", step_key: null });
  return { mode, title: v.title ?? "", story, files, questions: P.proto.ex.q.map(questionOf), answers };
}

function prototypeNeed() {
  const doc = new DOMParser().parseFromString(`<ul>${P.el("todo").innerHTML}</ul>`, "text/html");
  return [...doc.querySelectorAll("li")].map((li) => ({
    key: NEED_OF[li.querySelector("button")!.dataset.jump!]!, done: li.classList.contains("y"),
  }));
}

function prototypeLayout() {
  const f = P.flow();
  return {
    nodes: f.nodes.map((n) => ({
      id: n.id, x: n.position.x, y: n.position.y, width: n.style.width,
      data: { a: n.data.a, b: n.data.b, wait: !!n.data.wait, kind: n.data.k, tagged: !!n.data.tag },
    })),
    edges: f.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, wait: e.animated })),
    height: f.height,
  };
}

// ---- kịch bản: 10 ví dụ × câu trả lời × biến thể ------------------------------------------------------

type AnswerSet = "none" | "first" | "last";
type Variant = "as-is" | "no-recipient" | "run-other" | "where-other" | "no-volume" | "no-result";

const VARIANTS: Record<Variant, (v: ProtoV) => void> = {
  "as-is": () => {},
  "no-recipient": (v) => { v.to = ""; },
  "run-other": (v) => { v.run = "Khác"; v.runat = "Chạy sau khi kế toán chốt sổ"; },
  "where-other": (v) => { v.steps[0]!.w = "Khác"; v.steps.push({ w: v.steps[0]!.w, n: v.steps[0]!.n, a: ["làm lại"] }); },
  "no-volume": (v) => { v.freq = ""; v.golive = ""; v.teacher = "Chị Hoa"; },
  "no-result": (v) => { for (const s of v.steps) s.o = ""; },
};

function runScenario(exIndex: number | "generic", modeId: string, answerSet: AnswerSet, variant: Variant) {
  P.proto.setMode(modeId);
  const ex = exIndex === "generic" ? P.proto.GENERIC : P.proto.EX[exIndex]!;
  P.proto.load(ex);
  VARIANTS[variant](P.proto.v);
  const answers: Record<string, WorkIntakeAnswer> = {};
  if (answerSet !== "none") {
    for (const q of ex.q) {
      const o = answerSet === "first" ? q.o[0]! : q.o[q.o.length - 1]!;
      P.proto.setAns(q.k, o);
      const other = o === q.x ? `ghi chú cho ${q.k}` : null;
      if (other) P.proto.setOther(q.k, other);
      answers[qid(q)] = { question_id: qid(q), choice: o, other_text: other };
    }
  }
  const input = inputFromPrototype(MODE_OF[modeId]!, answers);
  // D7: tên kết quả = `have_after` của bước cuối có chữ (prototype: `ex.out` riêng của ví dụ) — đặt oracle theo luật.
  P.proto.ex.out = [...P.proto.v.steps].reverse().map((s) => (s.o ?? "").trim()).find(Boolean) ?? "Kết quả";
  P.proto.refresh();
  return { input };
}

const SCENARIOS: [string, number | "generic", string, AnswerSet, Variant][] = [];
P.proto.EX.forEach((ex, i) => {
  for (const a of ["none", "first", "last"] as AnswerSet[]) {
    for (const v of Object.keys(VARIANTS) as Variant[]) {
      if (a !== "first" && v !== "as-is") continue;
      SCENARIOS.push([`EX[${i}] ${ex.m} · trả lời ${a} · ${v}`, i, ex.m!, a, v]);
    }
  }
});
for (const m of ["office", "fs", "lc"]) SCENARIOS.push([`form trống · ${m}`, "generic", m, "none", "as-is"]);

describe("model ↔ prototype (oracle) trên 10 ví dụ", () => {
  it("có đủ 10 ví dụ (4 văn phòng, 3 shop, 3 nhà thuốc)", () => {
    expect(P.proto.EX.map((e) => e.m)).toEqual(["office", "office", "office", "office", "fs", "fs", "fs", "lc", "lc", "lc"]);
  });

  it.each(SCENARIOS)("%s", (_name, exIndex, modeId, answerSet, variant) => {
    const { input } = runScenario(exIndex, modeId, answerSet, variant);

    // giờ/tháng (thanh dưới, P:397)
    expect(`${formatHours(hours(input.story.volume), "vi-VN")} giờ/tháng`).toBe(P.el("bar2").textContent);
    // 9 mục (rail, P:396)
    expect(needItems(input)).toEqual(prototypeNeed());
    // sơ đồ luồng (FS + drawFlow, P:375-385, P:428)
    const layout = layoutFlow(buildFlowModel(input, VI_COPY), NO_FILE);
    expect({ ...layout, height: `${layout.height}px` }).toEqual(prototypeLayout());
  });
});

// ---- luật đơn lẻ mà 10 ví dụ không chạm tới ----------------------------------------------------------

const baseInput = (): IntakeModelInput => runScenario(0, "office", "none", "as-is").input;

describe("hours + formatHours", () => {
  it.each([
    [{ n: 1, per: "week", minutes: 180 }, 12],
    [{ n: 3, per: "day", minutes: 20 }, 26],
    [{ n: 1, per: "month", minutes: 30 }, 0.5],
    [{ n: null, per: "day", minutes: 20 }, 0],
  ] as const)("%o ⇒ %d giờ (day 26, week 4, month 1)", (volume, expected) => {
    expect(hours(volume)).toBeCloseTo(expected);
  });

  it("≥10 hoặc nguyên ⇒ số nguyên; còn lại 1 chữ thập phân; dấu thập phân theo ngôn ngữ", () => {
    expect(formatHours(12.4, "vi-VN")).toBe("12");
    expect(formatHours(7.5, "vi-VN")).toBe("7,5");
    expect(formatHours(9.96, "vi-VN")).toBe("10,0");
    expect(formatHours(3, "vi-VN")).toBe("3");
    expect(formatHours(7.5, "en-GB")).toBe("7.5");
    expect(formatHours(1234, "vi-VN")).toBe("1234");
  });
});

describe("needItems", () => {
  it("go-live chỉ có ở văn phòng", () => {
    const input = baseInput();
    expect(needItems(input).map((n) => n.key)).toContain("go_live");
    expect(needItems({ ...input, mode: "longchau" }).map((n) => n.key)).not.toContain("go_live");
  });

  it("chỉ tệp MẪU (input) tính là có tệp; bước cần nơi làm VÀ ít nhất một thao tác có chữ", () => {
    const input = baseInput();
    const onlyResults = { ...input, files: input.files.map((f) => ({ ...f, role: "result" as const })) };
    expect(needItems(onlyResults).find((n) => n.key === "input_files")!.done).toBe(false);
    const blankActions = { ...input, story: { ...input.story, steps: input.story.steps.map((s) => ({ ...s, actions: ["  "] })) } };
    expect(needItems(blankActions).find((n) => n.key === "steps")!.done).toBe(false);
  });
});

describe("câu trả lời (D9) + nhãn nguồn + tên kết quả (D7)", () => {
  const q = (over: Partial<AskBackQuestion> = {}): AskBackQuestion => ({
    question_id: "llm.x.1", origin: "llm", field: "output.steps", from: "story", text: "câu hỏi mẫu", options: ["Đúng", "Không phải"],
    allow_other: true, group: "do", node_label: "Ghép", kind: "choice", ...over,
  });

  it("chữ gõ chỉ thắng khi chọn phương án CUỐI (mở) của câu allow_other, hoặc chưa chọn gì", () => {
    expect(answerValue(q(), { question_id: "x", choice: "Không phải", other_text: "theo mã đơn" })).toBe("theo mã đơn");
    expect(answerValue(q(), { question_id: "x", choice: "Đúng", other_text: "theo mã đơn" })).toBe("Đúng");
    expect(answerValue(q(), { question_id: "x", choice: null, other_text: "theo mã đơn" })).toBe("theo mã đơn");
    expect(answerValue(q({ allow_other: false }), { question_id: "x", choice: "Không phải", other_text: "bỏ" })).toBe("Không phải");
    expect(isAnswered({ question_id: "x", choice: null, other_text: "  " })).toBe(false);
  });

  it("nhãn nguồn: bảng tất định (thiếu / tệp / lời kể / + cột trong file / + ảnh / xếp ưu tiên)", () => {
    expect(sourceLabelKind(q({ question_id: BANK_SCALE_ID, from: "missing" }))).toBe("scale");
    expect(sourceLabelKind(q({ from: "missing" }))).toBe("missing");
    expect(sourceLabelKind(q({ from: "file", file_ref: "a.csv" }))).toBe("file");
    expect(sourceLabelKind(q())).toBe("story");
    expect(sourceLabelKind(q({ file_ref: "BaoCaoQuy_mau.CSV" }))).toBe("story_table");
    expect(sourceLabelKind(q({ file_ref: "anh_loi.jpg" }))).toBe("story_image");
    expect(sourceLabelKind(q({ file_ref: "hop_dong.pdf" }))).toBe("story");
  });

  it("tên kết quả: have_after của bước cuối CÓ chữ; không bước nào có ⇒ mặc định", () => {
    const story = baseInput().story;
    expect(resultName(story, "Kết quả")).toBe("3 file chênh lệch");
    const steps = story.steps.map((s, i) => ({ ...s, have_after: i === 0 ? "File quỹ" : "  " }));
    expect(resultName({ ...story, steps }, "Kết quả")).toBe("File quỹ");
    expect(resultName({ ...story, steps: steps.map((s) => ({ ...s, have_after: "" })) }, "Kết quả")).toBe("Kết quả");
  });

  it("sixClearMissing: ô bắt buộc chỉ có khoảng trắng vẫn thiếu; ô không bắt buộc trống không thiếu", () => {
    const f = (field_id: SixRoField["field_id"], value: string, required: boolean): SixRoField =>
      ({ field_id, value, state: "override", required, stale: false });
    expect(sixClearMissing([f("problem.kpi", "   ", true), f("budget", "", false), f("goal.why", "x", true)])
      .map((x) => x.field_id)).toEqual(["problem.kpi"]);
  });
});

describe("sơ đồ luồng", () => {
  it("estH: đệm 20 + nhãn 17 + dòng theo số ký tự", () => {
    expect(estH({ tagged: false, a: "", b: "" }, 300)).toBe(20);
    expect(estH({ tagged: true, a: "x", b: "" }, 300)).toBe(20 + 17 + 18);
    expect(estH({ tagged: false, a: "x".repeat(37), b: "y".repeat(41) }, 300)).toBe(20 + 2 * 18 + 2 * 16);
  });

  it("3 nguồn ⇒ 2 cột, hàng 2 một node; mọi nguồn nối vào node xử lý đầu; không có xử lý ⇒ nối thẳng kết quả", () => {
    const model = { src: ["a", "b", "c"].map((a) => ({ a, b: "", wait: false })), proc: [], out: { a: "Kết quả", b: "", wait: false } };
    const layout = layoutFlow(model, NO_FILE);
    expect(layout.nodes.filter((n) => n.data.kind === "src").map((n) => [n.x, n.width])).toEqual([[0, 144], [156, 144], [0, 144]]);
    expect(layout.edges.map((e) => e.id)).toEqual(["s0>o", "s1>o", "s2>o"]);
    expect(layout.nodes.filter((n) => n.data.tagged).map((n) => n.id)).toEqual(["s0", "o"]);
  });

  it("không có tệp ⇒ một node nguồn chờ; cạnh chờ khi một đầu chờ", () => {
    const layout = layoutFlow({ src: [], proc: [{ a: "Ghép", b: "", wait: false }], out: { a: "Kết quả", b: "", wait: false } }, NO_FILE);
    expect(layout.nodes[0]!.data).toMatchObject({ a: NO_FILE, wait: true });
    expect(layout.edges).toEqual([
      { id: "s0>p0", source: "s0", target: "p0", wait: true },
      { id: "p0>o", source: "p0", target: "o", wait: false },
    ]);
  });
});

describe("duplicateAckPending (R-15)", () => {
  const check = (over: Partial<DuplicateCheck>): DuplicateCheck => ({
    check_id: "c1", checked_at: "2026-12-15T00:00:00Z", input_hash: "h", level: "possible", status: "ok", note: null, candidates: [], ...over,
  });
  const ack = (check_id: string) => ({ check_id, choice: "proceed_different" as const, target_ref: null, note: "khác", at: "2026-12-15T00:00:00Z" });

  it("chưa kiểm ⇒ chờ; ok + none ⇒ không chờ", () => {
    expect(duplicateAckPending(null, null)).toBe(true);
    expect(duplicateAckPending(check({ level: "none" }), null)).toBe(false);
  });

  it("có ứng viên hoặc chưa kiểm được ⇒ chờ tới khi ack ĐÚNG check_id", () => {
    expect(duplicateAckPending(check({}), null)).toBe(true);
    expect(duplicateAckPending(check({ status: "unavailable", level: "none" }), null)).toBe(true);
    expect(duplicateAckPending(check({}), ack("c0"))).toBe(true);
    expect(duplicateAckPending(check({ level: "strong" }), ack("c1"))).toBe(false);
  });
});

describe("PRE_SUBMIT (D30) — một tập cho đổi chế độ + merge_into", () => {
  it("khớp BE work_intake.PRE_SUBMIT; phiếu mới (null) là trước khi gửi; need_info sửa được nhưng KHÔNG pre-submit", () => {
    expect(PRE_SUBMIT).toEqual(["draft", "asking"]);
    expect(isPreSubmit(null)).toBe(true);
    expect(isPreSubmit("asking")).toBe(true);
    expect(SUBMITTER_EDITABLE).toContain("need_info");
    expect(isPreSubmit("need_info")).toBe(false);
  });
});

describe("khung nhìn sơ đồ = fitView của reactflow 11 (D33)", () => {
  // Số đo thật (harness s2fe-2-visual, EX[0]): bounds node đã đo 300×507; hộp sơ đồ 314×533 (390px) / 316×533 (1280px).
  const bounds = { x: 0, y: 0, width: 300, height: 507 };

  it("390px: đúng transform prototype translate(7.47619px, 13.8048px) scale(0.996825); 1280px: (8, 13, 1)", () => {
    const narrow = fitViewportV11(bounds, 314, 533, 0.3, 1);
    expect(narrow.zoom).toBeCloseTo(0.996825, 6);
    expect(narrow.x).toBeCloseTo(7.47619, 5);
    expect(narrow.y).toBeCloseTo(13.8048, 4);
    expect(fitViewportV11(bounds, 316, 533, 0.3, 1)).toEqual({ x: 8, y: 13, zoom: 1 });
  });

  it("lý do không dùng fitView của xyflow 13: lề số 0.05 bị hiểu là pixel (floor = 0) ⇒ zoom 1 ở 390px", () => {
    expect(getViewportForBounds(bounds, 314, 533, 0.3, 1, 0.05).zoom).toBe(1);
  });
});
