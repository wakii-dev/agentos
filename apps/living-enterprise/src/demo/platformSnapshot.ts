/**
 * Read-only snapshot of real digital workers on the AgentOS CI environment, taken 2026-11-07 with
 * GET requests only. Identity facts only: name, delegation level, workflow names, skill types.
 * Excluded: test workers, workers with no workflow, the "An Chờ Giao Fptshop" placeholder, and
 * every owner or person identifier. Workflow lists are truncated to the first three names.
 * Skill types were read from at most the first eight workflows of each worker.
 *
 * `ciRuns30d` is CI traffic, used only to rank relative volume. CI success rates were deliberately
 * NOT copied: they come from a test environment and must not be presented as performance.
 */
export interface PlatformWorkerSnapshot {
  name: string;
  delegationLevel: number;
  workflowCount: number;
  workflows: string[];
  skillTypes: string[];
  ciRuns30d: number;
}

/** Skill types whose platform `execution_mode` is "llm": the evidence for classifying a worker as AI. */
export const LLM_SKILL_TYPES: readonly string[] = ["extractor", "narrative"];

export const PLATFORM_SNAPSHOT_DATE = "2026-11-07";

/** Measured on CI, 30-day window: order-of-magnitude reference for simulated tokens and cost. */
export const PLATFORM_CI_TOTALS = {
  workers: 25,
  skillTypes: 17,
  runs: 3876,
  inputTokens: 4594305,
  outputTokens: 523908,
  costUsd: 15.3546,
} as const;

export const PLATFORM_WORKERS: PlatformWorkerSnapshot[] = [
  {
    name: "An Truy Vết Thao Tác",
    delegationLevel: 1,
    workflowCount: 1,
    workflows: [
      "Truy vết thao tác theo mã đơn / mã giao dịch (Log Center)"
    ],
    skillTypes: [
      "fetch",
      "transform",
      "detect",
      "reconcile",
      "approval",
      "action"
    ],
    ciRuns30d: 32
  },
  {
    name: "An Phân Tích Nhân Sự HRBP",
    delegationLevel: 1,
    workflowCount: 2,
    workflows: [
      "Báo cáo - Luân chuyển (Dược)",
      "Báo cáo - Nghỉ việc (Dược)"
    ],
    skillTypes: [
      "fetch",
      "detect",
      "transform",
      "report",
      "approval"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Hỗ Trợ CBNV",
    delegationLevel: 3,
    workflowCount: 2,
    workflows: [
      "Noti EHO (mRSA/ FPT Chat)",
      "Thông tin Fsmall"
    ],
    skillTypes: [
      "form_upload",
      "transform",
      "approval",
      "report",
      "action",
      "fetch",
      "extractor",
      "reconcile"
    ],
    ciRuns30d: 0
  },
  {
    name: "An QHLĐ Hợp Đồng Đánh Giá",
    delegationLevel: 3,
    workflowCount: 1,
    workflows: [
      "Thực hiện chạy Hợp đồng thử việc, HĐ lao động với CBNV"
    ],
    skillTypes: [
      "fetch",
      "transform",
      "approval",
      "action",
      "detect",
      "report"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Sàng Lọc Ứng Viên",
    delegationLevel: 3,
    workflowCount: 1,
    workflows: [
      "Tuyển dụng - xử lý hình ảnh và Sàng lọc CV"
    ],
    skillTypes: [
      "extractor",
      "transform",
      "evaluator",
      "report",
      "approval"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Dữ Liệu Tuyển Dụng TA",
    delegationLevel: 3,
    workflowCount: 1,
    workflows: [
      "TA_Báo Cáo Headcount BO và cảnh báo SLA tuyển dụng"
    ],
    skillTypes: [
      "fetch",
      "approval",
      "detect",
      "report"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Kiểm Tra KênhTíchHợp",
    delegationLevel: 1,
    workflowCount: 7,
    workflows: [
      "Đơn mua bảo hành boltech, hoàn tất trả hàng báo lỗi \"Hủy hợp…",
      "Lỗi lệch trạng thái đơn hàng RSA và POS",
      "[OmniSupport] Lỗi không đồng bộ cmt từ Fb về Omni – Comment…"
    ],
    skillTypes: [
      "fetch",
      "approval",
      "transform",
      "detect",
      "reconcile"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Điều Tra Đơn Hàng Thanh Toán",
    delegationLevel: 1,
    workflowCount: 3,
    workflows: [
      "Đơn hoàn tất báo \"Đơn hàng đã được ghi nhận thanh toán bằng…",
      "Hỗ trợ kiểm tra thông tin đơn hàng",
      "Kiểm tra SMS/ZNS/OTP"
    ],
    skillTypes: [
      "fetch",
      "detect",
      "transform",
      "reconcile",
      "report",
      "approval",
      "action"
    ],
    ciRuns30d: 106
  },
  {
    name: "An Xử Lý BHXH",
    delegationLevel: 3,
    workflowCount: 1,
    workflows: [
      "Quy trình kiểm tra, xử lý ticket chế độ BHXH"
    ],
    skillTypes: [
      "fetch",
      "extractor",
      "transform",
      "reconcile",
      "report",
      "approval",
      "action"
    ],
    ciRuns30d: 1
  },
  {
    name: "An Kiểm Soát Dữ Liệu Tiền Lương",
    delegationLevel: 1,
    workflowCount: 1,
    workflows: [
      "Nghiệp vụ đối chiếu tay các file excel: ví dụ C&B_Đối chiếu…"
    ],
    skillTypes: [
      "form_upload",
      "detect",
      "fetch",
      "reconcile",
      "transform",
      "report",
      "approval"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Xuất Dữ Liệu",
    delegationLevel: 3,
    workflowCount: 1,
    workflows: [
      "Hỗ trợ xuất data của chuỗi ICT"
    ],
    skillTypes: [
      "fetch",
      "approval",
      "action"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Quản Trị Truy Cập Cấu Hình",
    delegationLevel: 3,
    workflowCount: 4,
    workflows: [
      "Hỗ trợ thay đổi khu vực",
      "NCC chưa thấy được PO do chưa được phân quyền nhãn",
      "Phân quyền Confluence, Jira, tailieu"
    ],
    skillTypes: [
      "fetch",
      "action",
      "approval",
      "transform"
    ],
    ciRuns30d: 49
  },
  {
    name: "An Đối Soát Tài Chính",
    delegationLevel: 1,
    workflowCount: 1,
    workflows: [
      "Lỗi giao dịch thu hộ/ thẻ nạp đã thanh toán nhưng chưa trả k…"
    ],
    skillTypes: [
      "fetch",
      "detect"
    ],
    ciRuns30d: 0
  },
  {
    name: "An Điều Phối Ticket AMS",
    delegationLevel: 2,
    workflowCount: 4,
    workflows: [
      "Gắn trường monitor & chuyển team dự án (bước 5)",
      "Phản hồi kết quả cho requester (bước 8)",
      "Theo dõi SLA & nhắc assignee (bước 7)"
    ],
    skillTypes: [
      "transform",
      "fetch",
      "narrative",
      "approval",
      "action",
      "extractor",
      "detect"
    ],
    ciRuns30d: 1121
  }
];
