/**
 * Đồ thị quy trình của bài dạy (spec `teach-compose-v2` R-22 · R-26; D-26). SVG tầng dựng từ
 * CẠNH IR (đầu vào của từng kỹ năng, hoặc cạnh của một đề xuất nối dây); bố cục tính tất định ở
 * `teachLessonModel.layoutGraph` — không thư viện đồ thị. Node mang chữ cái + tên + trạng thái,
 * màu chỉ qua token ngữ nghĩa (`var(--color-*)`, rules §3.7).
 *
 * Bấm một node = xem thẻ kỹ năng đó (không sửa gì).
 */
import type { TeachSkillState, TeachSkillView } from "@/lib/teachLessonApi";
import { layoutGraph, SKILL_STATE_COPY, type GraphEdge } from "@/components/teach/teachLessonModel";

const NODE_W = 132;
const NODE_H = 44;
const GAP_X = 56;
const GAP_Y = 16;
const PAD = 8;

const STATE_STROKE: Record<TeachSkillState, string> = {
  proposed: "var(--color-line)",
  testing: "var(--color-status-info)",
  locked: "var(--color-status-ok)",
};

export interface TeachProcessGraphProps {
  skills: TeachSkillView[];
  edges: GraphEdge[];
  /** Nhãn cho trình đọc màn hình (đồ thị hiện tại hay đề xuất nối dây). */
  label: string;
  cursor?: string | null;
  onSelect?: (elementId: string) => void;
}

function shortName(name: string): string {
  return name.length > 16 ? `${name.slice(0, 15)}…` : name;
}

export function TeachProcessGraph({ skills, edges, label, cursor, onSelect }: TeachProcessGraphProps) {
  if (skills.length === 0) return null;
  const layout = layoutGraph(skills.map((skill) => skill.letter), edges);
  const byLetter = new Map(skills.map((skill) => [skill.letter, skill]));
  const at = new Map(layout.map((node) => [node.letter, {
    x: PAD + node.layer * (NODE_W + GAP_X),
    y: PAD + node.index * (NODE_H + GAP_Y),
  }]));
  const layers = Math.max(...layout.map((node) => node.layer)) + 1;
  const rows = Math.max(...layout.map((node) => node.index)) + 1;
  const width = PAD * 2 + layers * NODE_W + (layers - 1) * GAP_X;
  const height = PAD * 2 + rows * NODE_H + (rows - 1) * GAP_Y;
  const drawn = edges.filter(([from, to]) => at.has(from) && at.has(to) && from !== to);

  return (
    <div className="scrollbar-ui overflow-x-auto" data-testid="process-graph">
      <svg role="img" aria-label={label} width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
        <title>{label}</title>
        <defs>
          <marker id="teach-graph-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="var(--color-muted)" />
          </marker>
        </defs>
        {drawn.map(([from, to]) => {
          const a = at.get(from)!;
          const b = at.get(to)!;
          const x1 = a.x + NODE_W;
          const y1 = a.y + NODE_H / 2;
          const x2 = b.x;
          const y2 = b.y + NODE_H / 2;
          const mid = (x1 + x2) / 2;
          return (
            <path
              key={`${from}-${to}`}
              data-edge={`${from}->${to}`}
              d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`}
              fill="none"
              stroke="var(--color-muted)"
              strokeWidth={1.5}
              markerEnd="url(#teach-graph-arrow)"
            />
          );
        })}
        {layout.map((node) => {
          const skill = byLetter.get(node.letter)!;
          const pos = at.get(node.letter)!;
          const current = cursor === skill.element_id;
          return (
            <g
              key={node.letter}
              data-node={node.letter}
              transform={`translate(${pos.x},${pos.y})`}
              role={onSelect ? "button" : undefined}
              tabIndex={onSelect ? 0 : undefined}
              aria-label={`${skill.letter} · ${skill.name} · ${SKILL_STATE_COPY[skill.state]}`}
              onClick={onSelect ? () => onSelect(skill.element_id) : undefined}
              onKeyDown={onSelect ? (event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelect(skill.element_id);
                }
              } : undefined}
              style={onSelect ? { cursor: "pointer" } : undefined}
            >
              <rect
                width={NODE_W}
                height={NODE_H}
                rx={10}
                fill={current ? "var(--color-card-2)" : "var(--color-card)"}
                stroke={STATE_STROKE[skill.state]}
                strokeWidth={current ? 2.5 : 1.5}
              />
              <text x={10} y={18} fontSize={12} fontWeight={700} fill="var(--color-accent)">{skill.letter}</text>
              <text x={28} y={18} fontSize={12} fill="var(--color-ink)" data-i18n="user-content">{shortName(skill.name)}</text>
              <text x={10} y={35} fontSize={10} fill="var(--color-muted)">{SKILL_STATE_COPY[skill.state]}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
