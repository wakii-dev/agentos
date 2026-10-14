import { useIntl } from "react-intl";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { BrandAvatar } from "@/components/foundation/BrandAvatar";
import { useBuilderStepTypes } from "@/hooks/useBuilderGraph";
import { VISUAL_V2 } from "@/lib/featureFlags";
import type { Agent } from "@/types/api";

interface Props {
  agents: Agent[] | undefined;
}

export function AgentPicker({ agents }: Props) {
  const intl = useIntl();
  // Palette step types sourced from the validator via GET /builder/kinds, enriched
  // with FE presentation (label + color); falls back to the static catalog.
  const { stepTypes } = useBuilderStepTypes();

  return (
    <div className="shrink-0 space-y-2 overflow-y-auto p-3">
      <h3 className="text-xs font-semibold uppercase text-muted-foreground">
        {intl.formatMessage({ id: "builder.palette.title" })}
      </h3>
      {stepTypes.map((s) => (
        <Card
          key={s.type}
          draggable
          onDragStart={(e) => {
            e.dataTransfer.setData("application/reactflow", s.type);
            e.dataTransfer.effectAllowed = "move";
          }}
          className="cursor-grab active:cursor-grabbing"
          style={{ borderLeftColor: s.color, borderLeftWidth: 4 }}
        >
          <CardHeader className="p-3">
            <CardTitle className="text-sm">
              {intl.formatMessage({ id: s.label, defaultMessage: s.label.split(".").pop() })}
            </CardTitle>
          </CardHeader>
        </Card>
      ))}

      {agents && agents.length > 0 && (
        <>
          <h3 className="text-xs font-semibold uppercase text-muted-foreground pt-3">
            {intl.formatMessage({ id: "builder.palette.agents" })}
          </h3>
          {Object.entries(
            agents.reduce<Record<string, Agent[]>>((acc, a) => {
              const t = a.archetype || "other";
              (acc[t] = acc[t] || []).push(a);
              return acc;
            }, {}),
          ).map(([type, group]) => (
            <div key={type}>
              <div className="text-[11px] uppercase text-muted-foreground px-1 pt-1">{type}</div>
              {group.map((a) => (
                <Card
                  key={a.agent_id}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData("application/reactflow", a.archetype || "transform");
                    e.dataTransfer.setData("application/agent-json", JSON.stringify(a));
                    e.dataTransfer.effectAllowed = "move";
                  }}
                  className="cursor-grab active:cursor-grabbing mt-1"
                  style={{ borderLeftColor: "var(--accent)", borderLeftWidth: 3 }}
                >
                  <CardHeader className="p-2">
                    <div className="flex items-center gap-2">
                      {VISUAL_V2 && <BrandAvatar domain={a.archetype || "other"} size={32} />}
                      <CardTitle className="text-xs">{a.display_name}</CardTitle>
                    </div>
                  </CardHeader>
                </Card>
              ))}
            </div>
          ))}
        </>
      )}
    </div>
  );
}
