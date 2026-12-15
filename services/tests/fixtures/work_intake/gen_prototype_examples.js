// Regenerate the work-intake seed examples (AD-17) from the LOCKED prototype (spec
// work-intake, decision D13). It turns the 10 EX examples of docs/prototypes/work-intake.html
// into story-shaped examples and records what the PROTOTYPE itself computes (checklist,
// hours, 6 RÕ values), so the Python projection is tested against the locked prototype, not
// a hand copy. ONE run writes BOTH files (each fact has one copy):
//   services/runtime/work_intake/seed_examples.json — the served seed (GET
//     /work-intake/examples, read by services/runtime/work_intake/examples.py); keeps the
//     prototype's sha256 and version "prototype-<sha12>"; test_work_intake_story.py checks
//     the sha against the committed prototype.
//   services/tests/fixtures/work_intake/prototype_expected.json — TEST-ONLY sidecar keyed by
//     example index: the values the prototype computes (never shipped, never served).
//
// Usage (repo root):
//   node services/tests/fixtures/work_intake/gen_prototype_examples.js
// Evaluates the prototype's own script slices with `new Function` — run it only on the
// committed prototype (its sha is recorded in docs/prototypes/.baseline.json).
const fs = require("fs");
const crypto = require("crypto");
const path = process.argv[2] || "docs/prototypes/work-intake.html";
const html = fs.readFileSync(path, "utf8");
const sha = crypto.createHash("sha256").update(html).digest("hex");
const start = html.indexOf("const NEED_ALL=");
const end = html.indexOf("let v={},ans={}");
let src = html.slice(start, end);
// helpers the q() texts / RO val() need, copied verbatim from the prototype script
const tail = html.slice(end, html.indexOf("const RF=window.ReactFlow"));
const pick = (name) => {
  const i = html.indexOf(name);
  const j = html.indexOf("\n", i);
  return html.slice(i, j);
};
const extra = [
  pick("const acts=s=>"), pick("const RUN=["), pick("const runTxt=()=>"),
  pick("const whereTxt=()=>"), pick("const stepsTxt=()=>"), pick("const Q=()=>"),
  pick("const aval=k=>"), pick("const hours=()=>"), pick("const has=k=>"),
];
const roStart = html.indexOf("const RO=[");
const roEnd = html.indexOf("let ro={},roOk=false;");
const ro = html.slice(roStart, roEnd);
const body = `${src}\n${tail}\n${extra.join("\n")}\n${ro}\nreturn {EX,MODES,RO,NEED_ALL,WD,
  set:(e,m)=>{ex=e;mode=m;v=JSON.parse(JSON.stringify(e.v));v.steps.forEach(s=>{s.a=Array.isArray(s.a)?s.a:[s.a]});
   {const s=v.steps.find(s=>(WD[s.w]||{}).f&&s.w!=="Giấy, sổ tay")||v.steps[0];if(s&&(v.fin||[]).length){s.fi=v.fin;s.fo=v.fout||[];v.fin=[];v.fout=[]}}
   ans={};other={};return v},
  has, hours, setAns:(a)=>{ans=a}};`;
const P = new Function(body)();
const WHERE_ID = {
  "Hệ thống nội bộ": "internal_system", "Trang web bên ngoài": "external_website",
  "File Excel": "excel_file", "File dùng chung (Google Sheet, OneDrive)": "shared_file",
  "Email": "email", "Báo cáo, dashboard": "report_dashboard",
  "Sàn TMĐT, mạng xã hội": "marketplace_social", "Ứng dụng trên điện thoại": "mobile_app",
  "Tài liệu PDF": "pdf_document", "Giấy, sổ tay": "paper_notebook", "Khác": "other",
};
const MODE_ID = { office: "office", fs: "fptshop", lc: "longchau" };
const PER = { "ngày": "day", "tuần": "week", "tháng": "month" };
const RUN_ID = {
  "Tự động theo lịch": "schedule", "Tự động khi có dữ liệu mới": "on_new_data",
  "Tôi bấm chạy khi cần (thủ công)": "manual", "Khác": "other",
};
const EMAIL = { "Chỉ gửi đi (1 chiều)": "one_way", "Gửi và nhận thư trả lời (2 chiều)": "two_way" };
const KEY_ID = { title: "title", steps: "steps", fin: "input_files", freq: "volume_count",
  mins: "volume_minutes", run: "run_mode", to: "recipient", pic: "pic", golive: "go_live" };
const RO_ID = { now: "problem.current", pain: "problem.pain", want: "problem.ask",
  kpi: "problem.kpi", why: "goal.why", sys: "goal.systems", who: "goal.users",
  when: "deadline.target", roll: "deadline.roadmap", steps: "output.steps",
  res: "output.result", pic: "owner.pic", teach: "owner.teacher", rel: "owner.units",
  bud: "budget" };
const num = (s) => (s === "" || s == null ? null : Number(s));
const out = [];
const expected = [];
P.EX.forEach((e, idx) => {
  const mode = P.MODES.find((m) => m.id === e.m);
  const v = P.set(e, mode);
  const steps = v.steps.map((s, j) => {
    const st = { key: `s${j + 1}`, where: WHERE_ID[s.w] ?? null, actions: s.a };
    if (s.n) st.system_name = s.n;
    if (s.u) st.access_link = s.u;
    if (s.m) st.email_mode = EMAIL[s.m];
    if (s.o) st.have_after = s.o;
    return st;
  });
  const files = [];
  v.steps.forEach((s, j) => {
    (s.fi || []).forEach((f) => files.push({ file_name: f, role: "input", step_key: `s${j + 1}` }));
    (s.fo || []).forEach((f) => files.push({ file_name: f, role: "result", step_key: `s${j + 1}` }));
  });
  const story = {
    steps, pain: v.painpt || null,
    volume: { n: num(v.freq), per: PER[v.unit], minutes: num(v.mins) },
    run_mode: { kind: RUN_ID[v.run], detail: v.runat || null },
    go_live: { date: v.golive || null, why: v.whydate || null },
    recipient: v.to || null, pic_name: v.pic || null, teacher_name: v.teacher || null,
  };
  const need = P.NEED_ALL.filter((n) => mode.id === "office" || n[0] !== "golive");
  const checklist = P.NEED_ALL.map((n) => ({ key: KEY_ID[n[0]], done: P.has(n[0]),
    required: need.includes(n) }));
  // 6 RÕ with NO answers: every field whose prototype value does not read an example-only
  // question or the example's own `out` text (output.result reads ex.out — see the test).
  const six = {};
  P.RO.forEach((g) => g.f.forEach((f) => { six[RO_ID[f.k]] = f.val() || ""; }));
  const required = [];
  P.RO.forEach((g) => g.f.forEach((f) => {
    const r = typeof f.req === "function" ? f.req() : f.req;
    if (r) required.push(RO_ID[f.k]);
  }));
  out.push({ index: idx, mode: MODE_ID[e.m], dept: e.dept, out: e.out, title: v.title, story,
    files });
  expected.push({ index: idx, checklist, hours_text: P.hours(), six_ro: six, required });
});
const GEN = "services/tests/fixtures/work_intake/gen_prototype_examples.js";
const write = (file, doc) => fs.writeFileSync(file, JSON.stringify(doc, null, 1) + "\n");
write("services/runtime/work_intake/seed_examples.json", {
  version: `prototype-${sha.slice(0, 12)}`, source: "docs/prototypes/work-intake.html",
  sha256: sha, generator: GEN,
  note: "Seed examples (AD-17) generated from the prototype's EX examples; served verbatim by "
    + "GET /work-intake/examples.",
  examples: out,
});
write("services/tests/fixtures/work_intake/prototype_expected.json", {
  generator: GEN,
  note: "TEST-ONLY, keyed by seed example index: the values the prototype's own "
    + "NEED_ALL/has/hours/RO.val compute with no answers (P:290, P:368, P:431-437).",
  expected,
});
