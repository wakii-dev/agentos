import { describe, expect, it } from "vitest";
import { workflowOptions } from "@/lib/useWorkflowNames";

describe("workflowOptions — tên rỗng dùng tên dự phòng chung (#1781)", () => {
  it("tên rỗng trên bản ghi và trong lookup ⇒ tên dự phòng kèm mã, không phải mã làm đẹp", () => {
    const opts = workflowOptions(
      [{ workflow_id: "wf_unknown_9", workflow_name: "" }, { workflow_id: "wf_a", workflow_name: null }],
      (id) => (id === "wf_a" ? "Quy trình A" : undefined),
      "vi",
    );
    expect(opts.map((o) => o.label)).toEqual(["Quy trình A", "Quy trình chưa đặt tên (wf_unknown_9)"]);
  });

  it("lookup trả chuỗi rỗng (quy trình có trong danh sách nhưng không tên) ⇒ vẫn dự phòng", () => {
    const [opt] = workflowOptions([{ workflow_id: "wf_x", workflow_name: undefined }], () => "", "vi");
    expect(opt.label).toBe("Quy trình chưa đặt tên (wf_x)");
  });
});
