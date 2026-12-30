import type { BaDevMessage, BaDevThread, TeamRole, ThreadStatus } from "./vrBaDevSync";

export type BaDevWorkflowPhaseId =
  | "intake"
  | "shape"
  | "gate1_qa"
  | "build"
  | "gate2_done";

export interface BaDevWorkflowPhaseDef {
  id: BaDevWorkflowPhaseId;
  step: number;
  shortLabel: string;
  title: string;
  owner: "BA" | "DEV" | "BA + DEV" | "BA + AI";
  sla: string;
  goal: string;
  checklist: string[];
  exitGate: string;
}

export interface BaDevQaTemplate {
  id: string;
  label: string;
  severity: "blocker" | "non_blocker";
  prompt: string;
  optionA: string;
  optionB: string;
}

export const BA_DEV_WORKFLOW_PHASES: BaDevWorkflowPhaseDef[] = [
  {
    id: "intake",
    step: 1,
    shortLabel: "Intake",
    title: "Nhận task Jira & mở kênh",
    owner: "BA",
    sla: "< 30 phút",
    goal: "Gắn mã Jira, mời đủ BA/DEV/QA vào kênh cá nhân và xác nhận phạm vi ban đầu.",
    checklist: [
      "Gắn mã Jira hợp lệ (vd: PROJ-123)",
      "Mời thành viên qua Mã bàn (UID)",
      "Kiểm tra mô tả gốc & mục tiêu kinh doanh",
    ],
    exitGate: "Có ít nhất 2 thành viên hoặc Brief ban đầu",
  },
  {
    id: "shape",
    step: 2,
    shortLabel: "Shape",
    title: "Phân tích Requirement & AC",
    owner: "BA + AI",
    sla: "< 4 giờ",
    goal: "Bóc tách User Story, Acceptance Criteria (AC), luồng ngoại lệ và ràng buộc kỹ thuật.",
    checklist: [
      "Chốt danh sách AC đo lường được",
      "Xác định edge case & quyền truy cập",
      "DEV rà soát tính khả thi sơ bộ",
    ],
    exitGate: "Đủ dữ liệu để vào Gate 1 (hoặc tách câu hỏi)",
  },
  {
    id: "gate1_qa",
    step: 3,
    shortLabel: "Gate 1 · Q&A",
    title: "Làm rõ & Chốt Decision Log",
    owner: "BA + DEV",
    sla: "Blocker < 2h · Note < 1d",
    goal: "Tách câu hỏi thành Blocker (dừng build) / Non-blocker (làm song song) kèm Option A/B để chốt nhanh.",
    checklist: [
      "Mọi Blocker đều có Option A / Option B",
      "BA phản hồi & khóa ghi chú quyết định",
      "Đưa Decision Log đã chốt vào cửa sổ AI",
    ],
    exitGate: "0 Blocker đang mở (Open Blocker = 0)",
  },
  {
    id: "build",
    step: 4,
    shortLabel: "Build",
    title: "Triển khai code & AI hỗ trợ",
    owner: "DEV",
    sla: "Theo Sprint",
    goal: "DEV giao Decision Log cho AI Agent triển khai đúng AC đã khóa; phát sinh mới thì mở thẻ Q&A.",
    checklist: [
      "Gửi Decision Log vào cửa sổ AI chính",
      "Bám sát phạm vi đã chốt (tránh scope creep)",
      "Cập nhật tiến độ hoặc rủi ro phát sinh",
    ],
    exitGate: "Hoàn thành code + tự kiểm tra unit test",
  },
  {
    id: "gate2_done",
    step: 5,
    shortLabel: "Gate 2 · Chốt",
    title: "Nghiệm thu & Đồng bộ Jira",
    owner: "BA + DEV",
    sla: "< 4 giờ",
    goal: "Đối chiếu kết quả thực tế với AC + Decision Log, đóng kênh và xuất Markdown cập nhật ngược Jira.",
    checklist: [
      "Pass toàn bộ AC & Decision đã khóa",
      "Bấm Nghiệm thu & Đóng kênh",
      "Xuất Markdown Decision Log dán lên Jira",
    ],
    exitGate: "Trạng thái kênh = Resolved",
  },
];

export const BA_DEV_QA_TEMPLATES: BaDevQaTemplate[] = [
  {
    id: "edge_case",
    label: "Edge case?",
    severity: "blocker",
    prompt: "Khi xảy ra trường hợp ngoại lệ [mô tả], hệ thống nên xử lý thế nào?",
    optionA: "Chặn thao tác & báo lỗi rõ cho người dùng",
    optionB: "Cho phép tiếp tục & ghi log cảnh báo",
  },
  {
    id: "api_rule",
    label: "Rule / API?",
    severity: "blocker",
    prompt: "Quy tắc nghiệp vụ hoặc payload API cho trường [tên trường] đang chưa rõ:",
    optionA: "Bắt buộc nhập & validate phía server",
    optionB: "Cho phép để trống, dùng giá trị mặc định",
  },
  {
    id: "ui_copy",
    label: "UI / Copy?",
    severity: "non_blocker",
    prompt: "Nhờ BA chốt nhanh nội dung hiển thị / thông báo tại màn [tên màn]:",
    optionA: "Giữ thông điệp ngắn gọn theo mẫu hiện tại",
    optionB: "Hiển thị thêm hướng dẫn chi tiết",
  },
  {
    id: "scope_change",
    label: "Phạm vi?",
    severity: "non_blocker",
    prompt: "Yêu cầu bổ sung [mô tả] có đưa vào Sprint này hay tách ticket mới?",
    optionA: "Tách ticket Jira mới để giữ đúng deadline",
    optionB: "Gộp luôn vào task hiện tại & dời SLA",
  },
];

export const BA_DEV_SLA_RULES: Array<{
  type: string;
  target: string;
  action: string;
  tone: "rose" | "amber" | "emerald";
}> = [
  {
    type: "Blocker Q&A",
    target: "Phản hồi < 2 giờ",
    action: "Tự chuyển kênh sang waiting_info; tạm dừng Build phần bị ảnh hưởng.",
    tone: "rose",
  },
  {
    type: "Non-blocker",
    target: "Phản hồi < 1 ngày",
    action: "DEV tiếp tục làm theo Option A tạm định; BA xác nhận trước Gate 2.",
    tone: "amber",
  },
  {
    type: "Decision Log",
    target: "Khóa bất biến",
    action: "Chốt 1 lần, không sửa/xóa lịch sử; 1-click gửi thẳng vào AI Center.",
    tone: "emerald",
  },
];

export const BA_DEV_ROLE_MATRIX: Array<{
  role: TeamRole;
  title: string;
  duties: string;
}> = [
  {
    role: "ba",
    title: "Business Analyst",
    duties: "Mở kênh theo Jira, làm rõ AC, chốt Option A/B cho Q&A và nghiệm thu Gate 2.",
  },
  {
    role: "dev",
    title: "Developer",
    duties: "Rà soát kỹ thuật, đặt thẻ Blocker/Non-blocker kèm đề xuất, đẩy Decision vào AI và Build.",
  },
  {
    role: "pm",
    title: "Product Manager",
    duties: "Phân xử ưu tiên khi có scope creep hoặc Blocker quá hạn SLA.",
  },
  {
    role: "qa",
    title: "Quality Assurance",
    duties: "Đối chiếu test case theo Decision Log đã khóa và xác nhận chất lượng trước khi đóng.",
  },
];

export function deriveThreadWorkflowPhase(
  thread: BaDevThread,
  messageCount = 0,
): BaDevWorkflowPhaseId {
  if (thread.status === "resolved") return "gate2_done";
  if (thread.openBlockerCount > 0 || thread.status === "waiting_info") return "gate1_qa";
  if (thread.decisionCount > 0) return "build";
  if (messageCount > 0 || thread.memberUids.length >= 2) return "shape";
  return "intake";
}

export function getPhaseIndex(phase: BaDevWorkflowPhaseId): number {
  return BA_DEV_WORKFLOW_PHASES.findIndex((p) => p.id === phase);
}

export function formatThreadStatusLabel(status: ThreadStatus): string {
  switch (status) {
    case "waiting_info":
      return "Chờ làm rõ (Gate 1)";
    case "resolved":
      return "Đã nghiệm thu";
    default:
      return "Đang mở";
  }
}

export function buildJiraDecisionMarkdown(
  thread: BaDevThread,
  messages: BaDevMessage[],
): string {
  const header = thread.jiraKey ? `## [${thread.jiraKey}] ${thread.title}` : `## ${thread.title}`;
  const phase = deriveThreadWorkflowPhase(thread, messages.length);
  const phaseMeta = BA_DEV_WORKFLOW_PHASES.find((p) => p.id === phase);
  const openQuestions = messages.filter((m) => m.kind === "question" && m.resolutionStatus === "open");
  const resolvedDecisions = messages.filter(
    (m) => m.kind === "decision" || (m.kind === "question" && m.resolutionStatus === "resolved"),
  );

  const lines: string[] = [
    header,
    `- Trạng thái: ${formatThreadStatusLabel(thread.status)} (${phaseMeta?.shortLabel ?? phase})`,
    `- Blocker còn mở: ${thread.openBlockerCount} · Quyết định đã chốt: ${resolvedDecisions.length}`,
    "",
  ];

  if (resolvedDecisions.length > 0) {
    lines.push("### Decision Log (Đã khóa)");
    for (const d of resolvedDecisions) {
      if (d.kind === "question") {
        const picked =
          d.selectedOption === "A" && d.optionA
            ? `Option A (${d.optionA})`
            : d.selectedOption === "B" && d.optionB
              ? `Option B (${d.optionB})`
              : "Chốt riêng";
        lines.push(`- **Q:** ${d.body}`);
        lines.push(`  - **Chốt:** ${picked} — ${d.decisionNote} _(bởi ${d.resolvedByName || d.senderName})_`);
      } else {
        lines.push(`- **Decision:** ${d.body} _(bởi ${d.resolvedByName || d.senderName})_`);
      }
    }
    lines.push("");
  }

  if (openQuestions.length > 0) {
    lines.push("### Q&A đang chờ phản hồi");
    for (const q of openQuestions) {
      const tag = q.severity === "blocker" ? "BLOCKER" : "Non-blocker";
      lines.push(`- **[${tag}]** ${q.body} _(hỏi bởi ${q.senderName})_`);
    }
    lines.push("");
  }

  if (resolvedDecisions.length === 0 && openQuestions.length === 0) {
    lines.push("_Chưa có Q&A hoặc Decision Log nào trong kênh này._");
  }

  return lines.join("\n").trim();
}
