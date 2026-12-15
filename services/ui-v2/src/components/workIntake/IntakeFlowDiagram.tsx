/**
 * Sơ đồ luồng "Oshin số hiểu thế này" (spec work-intake T-17; prototype `#flow` + `drawFlow`, P:371-385).
 * Bố cục tất định của `workIntakeModel.layoutFlow` (W=300, G=12, GY=40, estH) vẽ bằng `@xyflow/react`
 * (thay `reactflow` 11 của prototype — cùng DOM `react-flow__*`); không import CSS của thư viện (AD-19): phần
 * tối thiểu prototype tự khai nằm trong `work-intake.css` dưới `.wi-flow`. Không kéo, không nối, không zoom.
 * Có bản chữ ẩn cho trình đọc màn hình (sơ đồ là hình, `aria-hidden`). Khung nhìn ban đầu KHÔNG dùng `fitView` của
 * xyflow 13 (lề số = pixel) mà tính bằng đúng phép `fitView` của reactflow 11 (`fitViewportV11`, D33).
 */
import { useEffect, useRef } from "react";
import {
  Background, Handle, MarkerType, Position, ReactFlow, useNodesStore, useReactFlow, useViewportStore,
  type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import {
  buildFlowModel, fitViewportV11, layoutFlow, type FlowNodeData, type IntakeModelInput,
} from "@/components/workIntake/workIntakeModel";
import { flowNoFile, flowTag, intakeCopy } from "@/components/workIntake/workIntakeCopy";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  srTitle: { id: "work.intake.flow.sr-title", defaultMessage: "Sơ đồ luồng xử lý", description: "Tiêu đề ẩn (trình đọc màn hình) của bản chữ sơ đồ luồng" },
  srLine: { id: "work.intake.flow.sr-line", defaultMessage: "{tag}: {a}{b, select, none {} other {, {b}}}", description: "Một dòng ẩn của bản chữ sơ đồ: {tag} = làn, {a} = tên node, {b} = dòng phụ ('none' nếu không có)" },
});

/** Kiểu literal (không phải interface) để khớp ràng buộc `Record<string, unknown>` của `Node.data`. */
type FlowNodeView = { [K in keyof FlowNodeData]: FlowNodeData[K] } & { tag: string };
type FlowNode = Node<FlowNodeView, "fn">;

function FlowNodeBox({ data }: NodeProps<FlowNode>) {
  return (
    <div className={`wi-fn wi-fn-${data.kind}${data.wait ? " wi-wait" : ""}`}>
      <Handle type="target" position={Position.Top} isConnectable={false} />
      {data.tag ? <span className="wi-fn-t">{data.tag}</span> : null}
      <b>{data.a}</b>
      {data.b ? <small>{data.b}</small> : null}
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </div>
  );
}

const NODE_TYPES = { fn: FlowNodeBox };
/** Màu đầu mũi tên (P:381): token paper, cùng màu ở cả hai theme. */
const EDGE_COLOR = { wait: "var(--color-paper-edge-wait)", ok: "var(--color-paper-edge-ok)" };
const MIN_ZOOM = 0.3;
const MAX_ZOOM = 1;

/**
 * Đặt khung nhìn MỘT lần khi mọi node đã có kích thước đo (như `fitView` lần đầu của reactflow 11 trong prototype;
 * đổi số node / chiều cao ⇒ `key` dựng lại sơ đồ ⇒ tính lại). "Đã đo" đọc thẳng `measured` của từng node: cờ
 * `nodesInitialized` của xyflow 13 không bật khi không dùng `fitView` (đo thử: luôn `false`).
 */
function FitViewV11() {
  const measured = useNodesStore((s) => s.nodeLookup.size > 0
    && [...s.nodeLookup.values()].every((n) => (n.measured?.width ?? 0) > 0 && (n.measured?.height ?? 0) > 0));
  const width = useViewportStore((s) => s.width);
  const height = useViewportStore((s) => s.height);
  const { getNodes, getNodesBounds, setViewport } = useReactFlow();
  const done = useRef(false);
  useEffect(() => {
    if (done.current || !measured || width <= 0 || height <= 0) return;
    done.current = true;
    void setViewport(fitViewportV11(getNodesBounds(getNodes()), width, height, MIN_ZOOM, MAX_ZOOM));
  }, [measured, width, height, getNodes, getNodesBounds, setViewport]);
  return null;
}

const SR_ONLY = { position: "absolute", width: 1, height: 1, overflow: "hidden", clipPath: "inset(50%)", whiteSpace: "nowrap" } as const;

export function IntakeFlowDiagram({ input }: { input: IntakeModelInput }) {
  const layout = layoutFlow(buildFlowModel(input, intakeCopy()), flowNoFile());
  const nodes: FlowNode[] = layout.nodes.map((n) => ({
    id: n.id, type: "fn", position: { x: n.x, y: n.y }, style: { width: n.width },
    data: { ...n.data, tag: n.data.tagged ? flowTag(n.data.kind) : "" },
  }));
  const edges: Edge[] = layout.edges.map((e) => ({
    id: e.id, source: e.source, target: e.target, animated: e.wait, className: e.wait ? "wait" : "ok",
    markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: e.wait ? EDGE_COLOR.wait : EDGE_COLOR.ok },
  }));
  const lanes = layout.nodes.map((n) => ({ ...n.data, tag: flowTag(n.data.kind) }));
  return (
    <>
      <div className="wi-flow" style={{ height: layout.height }} aria-hidden="true" data-testid="wi-flow">
        <ReactFlow
          // Đổi số node / chiều cao ⇒ dựng lại để fitView chạy lại như prototype (`key` P:385).
          key={`${nodes.length}:${layout.height}`}
          nodes={nodes} edges={edges} nodeTypes={NODE_TYPES}
          minZoom={MIN_ZOOM} maxZoom={MAX_ZOOM}
          nodesDraggable={false} nodesConnectable={false} elementsSelectable={false} panOnDrag={false}
          zoomOnScroll={false} zoomOnPinch={false} zoomOnDoubleClick={false} preventScrolling={false}
        >
          <Background gap={14} size={1} />
          <FitViewV11 />
        </ReactFlow>
      </div>
      <div style={SR_ONLY}>
        <p>{t(MSG.srTitle)}</p>
        <ol>
          {lanes.map((d, i) => (
            <li key={i}>{t(MSG.srLine, { tag: d.tag, a: d.a, b: d.b || "none" })}</li>
          ))}
        </ol>
      </div>
    </>
  );
}
