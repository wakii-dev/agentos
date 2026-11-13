/**
 * Chiếu bản nháp phiên dạy (envelope `GET /teach/{id}`) sang thứ người dùng đọc
 * được — **thuần**, không I/O, nên test được bằng dữ liệu cố định.
 *
 * Nguồn dữ liệu là `teachSessionGet` (`ipcTeachLive.ts` → host `teach_session_get`),
 * trả `unknown`: host chuyển tiếp nguyên envelope `{ok, data}` của route portal
 * (`services/api/routes_teams_drafts.py::get_draft`). Module này là chỗ DUY NHẤT
 * biết hình dạng đó ở webview Cowork, nên mọi field đọc phòng thủ (thiếu → rỗng,
 * KHÔNG bịa). Khuôn tham chiếu (cùng luật chiếu): portal
 * `services/ui-v2/src/components/teach/teachDraftModel.ts`.
 *
 * Ba câu người dùng cần trả lời ở Cowork (spec cowork-teach-draft-samples R-3):
 * hệ thống *hiểu việc* của tôi thế nào · nó sẽ làm *những bước* nào · phiên đang
 * giữ *những file mẫu* nào.
 */

/** Một bước của quy trình, đã sẵn sàng render. */
export type TeachStepView = {
  readonly id: string;
  /** Tên hiển thị; rỗng ⇒ component hiện "Bước chưa đặt tên". */
  readonly name: string;
  /** Việc của bước, một câu (có thể rỗng). */
  readonly mission: string;
  /** Nhãn tiếng Việt của loại việc. */
  readonly kindLabel: string;
  /** Nguồn dữ liệu bước này đọc (nếu biết). */
  readonly sources: readonly string[];
  /**
   * Bước "làm trên máy" (device recording). Lấy từ `config_draft` của proposal
   * card (BE `_device_source.device_card_config`). `isDevice` khi
   * `access_method === "device_recording"` VÀ có `stepKey` — khoá mà Cowork ghi
   * và server bind (`teach_step_recordings`). Không phải device ⇒ `stepKey` rỗng,
   * `isDevice` false (không bịa).
   */
  readonly isDevice: boolean;
  /** Khoá ghi/bind của bước device (`config_draft.step_key`); rỗng nếu không phải device. */
  readonly stepKey: string;
  /** Loại thao tác đề xuất (`config_draft.proposed_effect`): chỉ đọc / có ghi. */
  readonly proposedEffect: "read" | "write" | null;
  /** Địa chỉ mở sẵn khi ghi (`config_draft.target_url`), nếu là http(s); null nếu không có. */
  readonly targetUrl: string | null;
};

/** `config_draft.access_method` của một bước device — khớp BE `DEVICE_ACCESS_METHOD`. */
const DEVICE_ACCESS_METHOD = "device_recording";

/** Những gì hệ thống đã hiểu — để người dùng sửa bằng lời nếu sai. */
export type TeachUnderstandingView = {
  readonly summary: string;
  readonly dataSources: readonly { name: string; description: string }[];
  /** Câu hỏi CHẶN (một bước chưa dựng được) — tô màu cảnh báo, cổng kích hoạt. */
  readonly openQuestions: readonly string[];
  /** Câu hỏi thêm của bước phân tích (`clarification_needed`) — ghi chú, KHÔNG chặn. */
  readonly notes: readonly string[];
  readonly rules: readonly string[];
};

/** Một file mẫu phiên đang giữ — danh tính hiển thị (slot · tên · cột). */
export type TeachSampleView = {
  readonly slot: string;
  readonly filename: string;
  readonly columns: readonly string[];
};

/** Bản nháp đã chiếu — cái `TeachDraftCard` render. */
export type TeachDraftView = {
  readonly understanding: TeachUnderstandingView;
  readonly steps: readonly TeachStepView[];
  readonly samples: readonly TeachSampleView[];
  /** Số câu hỏi quy tắc CHẶN còn chờ — cổng kích hoạt (422 nếu > 0). */
  readonly ruleQuestionCount: number;
};

/** Nhãn tiếng Việt cho loại kỹ năng (không dùng từ kỹ thuật ở bề mặt người dùng).
 * Cùng bảng với BE `chat_build_summary.KIND_LABELS_VI` (câu chat sau khi dựng đội). */
const KIND_LABELS: Record<string, string> = {
  form_upload: "Nhận file",
  fetch: "Lấy dữ liệu",
  upload: "Nhận file",
  api: "Gọi hệ thống",
  transform: "Xử lý dữ liệu",
  reconcile: "Đối soát",
  report: "Lập báo cáo",
  approval: "Chờ duyệt",
  notify: "Thông báo",
  db_insert: "Ghi vào hệ thống",
  action: "Ghi vào hệ thống",
};

export function stepKindLabel(skillType: unknown): string {
  if (typeof skillType !== "string" || skillType === "") {
    return "Việc khác";
  }
  return KIND_LABELS[skillType] ?? "Việc khác";
}

// ── Đọc phòng thủ (envelope là `unknown`) ────────────────────────────────────

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

/** Bóc `data` khỏi envelope `{ok, data}`; một số route trả phẳng. */
function unwrap(envelope: unknown): Record<string, unknown> {
  const root = asRecord(envelope);
  return "data" in root ? asRecord(root.data) : root;
}

/** Những gì hệ thống đã hiểu (từ `analysis`). */
export function draftUnderstanding(envelope: unknown): TeachUnderstandingView {
  const analysis = asRecord(unwrap(envelope).analysis);
  const dataSources = asArray(analysis.data_sources)
    .map((raw) => {
      const source = asRecord(raw);
      return { name: asString(source.name).trim(), description: asString(source.description).trim() };
    })
    .filter((source) => source.name !== "" || source.description !== "");
  const rules = asArray(analysis.business_rules)
    .map((raw) => {
      const rule = asRecord(raw);
      return [asString(rule.condition).trim(), asString(rule.action).trim()]
        .filter((text) => text !== "")
        .join(" → ");
    })
    .filter((text) => text !== "");
  // R-2 (teach-unpivot-honest-build): chỉ câu hỏi quy tắc CHẶN là câu hỏi; câu hỏi tự do
  // của bước phân tích (`clarification_needed`) là ghi chú — nó không gắn với bước nào
  // chưa dựng, nên không được trông như một cổng chặn. Một câu có ở cả hai nguồn hiện
  // MỘT lần, dưới dạng câu hỏi.
  const openQuestions = [...new Set(proposalRuleQuestions(envelope))];
  const asked = new Set(openQuestions);
  const notes = [
    ...new Set(
      asArray(analysis.clarification_needed)
        .map((raw) => asString(raw).trim())
        .filter((text) => text !== "" && !asked.has(text)),
    ),
  ];
  return {
    summary: asString(analysis.summary).trim(),
    dataSources,
    rules,
    openQuestions,
    notes,
  };
}

/**
 * Câu hỏi quy tắc CÒN CHỜ người dạy (A3): đọc `team_proposal.rule_questions`,
 * chỉ lấy câu CHẶN (`blocking !== false`) và KHÔNG phải câu danh sách của bước lặp
 * (`map_step_id` rỗng). Cùng luật cổng BE `_teams_contract.open_rule_questions` và
 * Portal `openRuleQuestions` — đây là tập quyết định 422 khi kích hoạt, và là
 * nguồn DUY NHẤT của `openQuestions` (`clarification_needed` là ghi chú — R-2).
 */
export function proposalRuleQuestions(envelope: unknown): string[] {
  const proposal = asRecord(unwrap(envelope).team_proposal);
  return asArray(proposal.rule_questions)
    .map(asRecord)
    .filter((item) => item.blocking !== false && asString(item.map_step_id) === "")
    .map((item) => asString(item.question).trim())
    .filter((text) => text !== "");
}

/** Các bước của bản nháp, theo đúng thứ tự server trả về. */
export function draftSteps(envelope: unknown): TeachStepView[] {
  const proposal = asRecord(unwrap(envelope).team_proposal);
  const skills = asArray(proposal.skills);
  if (skills.length > 0) {
    return skills.map((raw) => {
      const card = asRecord(raw);
      const device = deviceFields(card);
      return {
        id: asString(card.id),
        name: asString(card.name).trim(),
        mission: asString(card.mission).trim(),
        kindLabel: stepKindLabel(card.skill_type),
        sources: asArray(card.sources).map(asString).filter((s) => s !== ""),
        ...device,
      };
    });
  }
  // Bản nháp cũ: chỉ có sơ đồ, chưa có thẻ kỹ năng → vẫn hiện số bước, không bịa tên.
  const graph = asRecord(unwrap(envelope).current_graph);
  return asArray(graph.nodes).map((raw) => {
    const node = asRecord(raw);
    return {
      id: asString(node.id),
      name: "",
      mission: "",
      kindLabel: stepKindLabel(node.type),
      sources: [],
      ...NON_DEVICE,
    };
  });
}

/** Mặc định cho bước KHÔNG phải device (sơ đồ cũ không mang config_draft). */
const NON_DEVICE = { isDevice: false, stepKey: "", proposedEffect: null, targetUrl: null } as const;

/**
 * Đọc phần device của một proposal card từ `config_draft` — thuần, không bịa.
 * Là device khi `access_method === "device_recording"` VÀ `step_key` không rỗng.
 */
function deviceFields(card: Record<string, unknown>): {
  isDevice: boolean;
  stepKey: string;
  proposedEffect: "read" | "write" | null;
  targetUrl: string | null;
} {
  const cfg = asRecord(card.config_draft);
  const accessMethod = asString(cfg.access_method).trim().toLowerCase();
  const stepKey = asString(cfg.step_key).trim();
  if (accessMethod !== DEVICE_ACCESS_METHOD || stepKey === "") return { ...NON_DEVICE };
  const effectRaw = asString(cfg.proposed_effect).trim();
  const proposedEffect = effectRaw === "read" || effectRaw === "write" ? effectRaw : null;
  const url = asString(cfg.target_url).trim();
  const targetUrl = /^https?:\/\//i.test(url) ? url : null;
  return { isDevice: true, stepKey, proposedEffect, targetUrl };
}

/** File mẫu phiên đang giữ (từ `uploaded_samples`). */
export function draftSamples(envelope: unknown): TeachSampleView[] {
  return asArray(unwrap(envelope).uploaded_samples).map((raw) => {
    const sample = asRecord(raw);
    return {
      slot: asString(sample.slot),
      filename: asString(sample.filename),
      columns: asArray(sample.columns).map(asString).filter((c) => c !== ""),
    };
  });
}

/** `true` khi slot thuộc nhóm đầu ra (`output` / `intake:output`); còn lại coi là đầu vào. */
export function isOutputSlot(slot: string): boolean {
  const tail = slot.includes(":") ? slot.slice(slot.lastIndexOf(":") + 1) : slot;
  return tail.trim().toLowerCase() === "output";
}

/** Tách file mẫu thành hai nhóm: đầu vào (mặc định) và đầu ra. */
export function splitSamples(samples: readonly TeachSampleView[]): {
  input: TeachSampleView[];
  output: TeachSampleView[];
} {
  const input: TeachSampleView[] = [];
  const output: TeachSampleView[] = [];
  for (const s of samples) {
    (isOutputSlot(s.slot) ? output : input).push(s);
  }
  return { input, output };
}

/** Chiếu toàn bộ bản nháp từ envelope — rỗng khi chưa có gì (không bịa). */
export function teachDraftView(envelope: unknown): TeachDraftView {
  return {
    understanding: draftUnderstanding(envelope),
    steps: draftSteps(envelope),
    samples: draftSamples(envelope),
    ruleQuestionCount: proposalRuleQuestions(envelope).length,
  };
}

/**
 * `true` khi bản nháp ĐÃ có phần "hiểu việc" (tóm tắt / nguồn dữ liệu / quy tắc /
 * câu hỏi còn thiếu) — cổng mở nút "Tạo công việc" (propose). Thuộc luật chiếu
 * draft nên sống ở model, không lặp trong component.
 */
export function hasUnderstanding(view: TeachDraftView): boolean {
  const u = view.understanding;
  return (
    u.summary !== "" ||
    u.dataSources.length > 0 ||
    u.rules.length > 0 ||
    u.openQuestions.length > 0 ||
    // R-2: câu hỏi thêm của bước phân tích giờ ở `notes` — vẫn là "đã hiểu việc".
    u.notes.length > 0
  );
}

/** `true` khi bản nháp chưa có gì để hiện — dùng cho trạng thái rỗng. */
export function draftIsEmpty(view: TeachDraftView): boolean {
  return (
    view.understanding.summary === "" &&
    view.understanding.dataSources.length === 0 &&
    view.understanding.rules.length === 0 &&
    view.understanding.openQuestions.length === 0 &&
    view.understanding.notes.length === 0 &&
    view.steps.length === 0 &&
    view.samples.length === 0
  );
}

/**
 * Các bước "làm trên máy" CHƯA được ghi (pending) — để tab Dạy việc hiện nút
 * "Ghi cho bước này". Pending = bước device (`view.steps[].isDevice`) có
 * `stepKey` KHÔNG nằm trong `boundStepKeys` (các step đã bound recording,
 * `GET /devices/recordings/sessions/{id}`). Thuần, không I/O.
 */
export function pendingDeviceSteps(
  steps: readonly TeachStepView[],
  boundStepKeys: readonly string[],
): TeachStepView[] {
  const bound = new Set(boundStepKeys);
  return steps.filter((step) => step.isDevice && step.stepKey !== "" && !bound.has(step.stepKey));
}
