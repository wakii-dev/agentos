/**
 * "Nhân sự Agent" — sơ đồ tổ chức (org-chart) Phòng → Tổ → Nhân viên
 * (Category → Archetype → Persona). Spec docs/specs/agent-org-chart.html.
 *
 * Read-only org tree. Rendered as a SCROLLABLE HTML/CSS hierarchy (Phòng sections →
 * a wrapping grid of Tổ cards → expandable persona chips) — NOT a fit-all node graph.
 * History: an @xyflow/react + dagre diagram of this 7-Phòng × 13-Tổ tree only ever
 * fit into the canvas at scale ~0.3 (68px nodes, ~4px text, 8%-opacity fill) and so
 * read as a BLANK canvas to users — fit-all is fundamentally incompatible with
 * readability at this breadth. An HTML tree renders every card at full, legible size
 * and scrolls, which removes that whole failure class.
 */
import { useMemo, useState, useCallback } from 'react';
import { useIntl } from 'react-intl';
import { useQuery } from '@tanstack/react-query';
import { Search, Building2, Users, UserRound, Star, ChevronDown, ChevronRight } from 'lucide-react';

import { api } from '@/lib/api';
import type { OrgChartDept } from '@/types/api';
import { PageHeader } from '@/components/composite/PageHeader';
import { Input } from '@/components/ui/input';
import { EmptyState } from '@/components/composite/EmptyState';
import { BrandAvatar } from '@/components/foundation';

function matches(q: string, ...fields: (string | undefined)[]): boolean {
  if (!q) return true;
  const needle = q.toLowerCase();
  return fields.some((f) => (f ?? '').toLowerCase().includes(needle));
}

export default function AgentOrg() {
  const intl = useIntl();
  const [search, setSearch] = useState('');
  // Personas (real "An X" agents) are COLLAPSED by default so the tree stays scannable;
  // click a Tổ to reveal its nhân viên. `expanded` holds the team-ids showing staff.
  const [expanded, setExpanded] = useState<Set<string>>(new Set());
  // Global "show all nhân viên" toggle — one click reveals every Tổ's staff at once.
  const [showAll, setShowAll] = useState(false);

  const { data, isLoading, isError } = useQuery<OrgChartDept[]>({
    queryKey: ['org-chart'],
    queryFn: () => api.getOrgChart(),
    staleTime: 5 * 60_000,
  });

  const lvlDept = intl.formatMessage({ id: 'org.level.department', defaultMessage: 'Phòng' });
  const lvlTeam = intl.formatMessage({ id: 'org.level.team', defaultMessage: 'Tổ' });

  const toggleTeam = useCallback((id: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }, []);

  // Build the filtered Phòng → Tổ → (agents) model from the API payload.
  const { depts, empty } = useMemo(() => {
    const q = search.trim();
    const out = (data ?? []).map((dept) => {
      const teams = (dept.teams ?? [])
        .filter((team) => {
          const teamHit = matches(q, team.display_name, team.archetype, team.role_persona, dept.label, dept.label_en);
          const memberHit = (team.members ?? []).some((m) => matches(q, m.persona, m.agent_id));
          return teamHit || memberHit;
        })
        .map((team) => {
          // The ★ role persona heads the Tổ (shown on the card). The persona CHILD
          // chips are the real agent instances ("An X") only.
          const agents = (team.members ?? []).filter((m) => m.kind === 'agent');
          const shown = q ? agents.filter((m) => matches(q, m.persona, m.agent_id)) : agents;
          return { ...team, agents, shown };
        });
      // "Nhân viên" counts the real agent INSTANCES only (not the ★ role persona,
      // which heads the Tổ and is shown on the card, not as a chip) — so the header
      // number matches the persona chips actually rendered when a Tổ is expanded.
      const memberCount = teams.reduce((acc, tm) => acc + tm.agents.length, 0);
      return { ...dept, _teams: teams, _memberCount: memberCount };
    }).filter((dept) => dept._teams.length > 0);
    return { depts: out, empty: out.length === 0 };
  }, [data, search]);

  return (
    <div className="flex h-full flex-col gap-4">
      <PageHeader
        title={intl.formatMessage({ id: 'org.title', defaultMessage: 'Sơ đồ tổ chức' })}
        subtitle={intl.formatMessage({ id: 'org.subtitle', defaultMessage: 'Nhân sự Agent · Phòng → Tổ → Nhân viên' })}
      />
      <div className="flex items-center gap-2">
        <div className="relative max-w-xs flex-1">
          <Search strokeWidth={1.5} className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            data-testid="org-search"
            className="pl-9"
            placeholder={intl.formatMessage({ id: 'org.searchPlaceholder', defaultMessage: 'Tìm persona, Tổ, Phòng…' })}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label={intl.formatMessage({ id: 'org.searchPlaceholder', defaultMessage: 'Tìm persona, Tổ, Phòng…' })}
          />
        </div>
        <button
          type="button"
          data-testid="org-toggle-staff"
          onClick={() => setShowAll((v) => !v)}
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-paper px-3 py-2 text-small font-medium shadow-1 transition-shadow hover:shadow-2"
        >
          <UserRound className="h-4 w-4 text-muted-foreground" strokeWidth={1.5} aria-hidden />
          {showAll
            ? intl.formatMessage({ id: 'org.hideStaff', defaultMessage: 'Ẩn nhân viên' })
            : intl.formatMessage({ id: 'org.showStaff', defaultMessage: 'Hiện nhân viên' })}
        </button>
      </div>

      <div
        data-testid="org-canvas"
        className="relative min-h-[60vh] flex-1 overflow-auto rounded-xl border border-line bg-bg p-4"
      >
        {isLoading ? (
          <div role="status" className="flex h-full items-center justify-center text-muted-foreground">
            …<span className="sr-only">{intl.formatMessage({ id: 'common.loading', defaultMessage: 'Đang tải…' })}</span>
          </div>
        ) : isError ? (
          <EmptyState title={intl.formatMessage({ id: 'org.error', defaultMessage: 'Không tải được sơ đồ tổ chức' })} description="" />
        ) : empty ? (
          <EmptyState title={intl.formatMessage({ id: 'org.empty', defaultMessage: 'Không có kết quả' })} description="" />
        ) : (
          <div className="flex flex-col gap-6">
            {depts.map((dept) => (
              <section key={dept.category_id} className="flex flex-col gap-3">
                {/* Phòng (department) header */}
                <div
                  data-testid="org-dept-node"
                  className="flex items-center gap-3 rounded-xl border border-line bg-accent-soft px-4 py-3 shadow-1"
                >
                  <Building2 className="h-5 w-5 shrink-0 text-accent" strokeWidth={1.5} aria-hidden />
                  <div className="min-w-0 flex-1">
                    <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{lvlDept}</div>
                    <div className="text-h3 truncate font-semibold">{dept.label}</div>
                  </div>
                  <div className="shrink-0 text-tiny text-muted-foreground">
                    {dept._teams.length} {lvlTeam} · {dept._memberCount} {intl.formatMessage({ id: 'org.level.employee', defaultMessage: 'nhân viên' })}
                  </div>
                </div>

                {/* Tổ (team/archetype) cards — wrap into a responsive grid, indented
                    under the Phòng with a left accent rail so the hierarchy reads. */}
                <div className="ml-2 border-l-2 border-line-soft pl-4">
                  {/* min(100%,260px) so a single column shrinks to the container on
                      narrow screens instead of forcing horizontal scroll. */}
                  <div role="list" className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,260px),1fr))] gap-3">
                    {dept._teams.map((team) => {
                      const teamId = `team:${dept.category_id}:${team.archetype}`;
                      const isOpen = showAll || expanded.has(teamId) || (!!search.trim() && team.shown.length > 0);
                      const canExpand = team.agents.length > 0;
                      return (
                        <div
                          key={teamId}
                          role="listitem"
                          data-testid="org-team-node"
                          className="rounded-lg border border-line bg-paper px-4 py-3 shadow-1 transition-shadow hover:shadow-2"
                        >
                          <button
                            type="button"
                            onClick={() => canExpand && toggleTeam(teamId)}
                            className={`flex w-full items-start gap-2 text-left ${canExpand ? 'cursor-pointer' : 'cursor-default'}`}
                            aria-expanded={canExpand ? isOpen : undefined}
                            title={canExpand ? (isOpen ? intl.formatMessage({ id: 'org.hideStaff', defaultMessage: 'Ẩn nhân viên' }) : intl.formatMessage({ id: 'org.viewStaff', defaultMessage: 'Xem nhân viên' })) : undefined}
                          >
                            <Users className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" strokeWidth={1.5} aria-hidden />
                            <div className="min-w-0 flex-1">
                              <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{lvlTeam}</div>
                              <div className="text-small font-medium">{team.display_name}</div>
                              <div className="mt-1 flex items-center gap-1 text-tiny text-accent">
                                <Star className="h-3 w-3 shrink-0 fill-current" aria-hidden />
                                <span className="sr-only">{intl.formatMessage({ id: 'org.teamHead', defaultMessage: 'trưởng tổ' })}: </span>{team.role_persona}
                                {team.execution_mode ? <span className="text-muted-foreground">· {team.execution_mode}</span> : null}
                              </div>
                            </div>
                            {canExpand && (
                              <span className="flex shrink-0 items-center gap-0.5 text-tiny text-muted-foreground" data-testid="org-team-staff">
                                {team.agents.length}
                                {isOpen ? <ChevronDown className="h-3.5 w-3.5" aria-hidden /> : <ChevronRight className="h-3.5 w-3.5" aria-hidden />}
                              </span>
                            )}
                          </button>

                          {/* Nhân viên (persona) chips — the real "An X" agent instances. */}
                          {isOpen && team.shown.length > 0 && (
                            <ul className="mt-3 flex flex-col gap-1.5 border-t border-line-soft pt-3">
                              {team.shown.map((m, i) => (
                                <li
                                  key={`${teamId}:${m.agent_id ?? i}`}
                                  data-testid="org-persona-node"
                                  className="flex items-center gap-2 rounded-md bg-bg px-2 py-1.5"
                                >
                                  {/*
                                   * Decorative: the persona name sits adjacent; hide the
                                   * raw archetype slug BrandAvatar exposes from SR.
                                   */}
                                  <span aria-hidden><BrandAvatar domain={team.archetype} size={32} /></span>
                                  <div className="min-w-0 flex-1">
                                    <div className="text-small truncate">{m.persona}</div>
                                    {m.status ? <div className="text-tiny text-muted-foreground">{m.status}</div> : null}
                                  </div>
                                  <UserRound className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
