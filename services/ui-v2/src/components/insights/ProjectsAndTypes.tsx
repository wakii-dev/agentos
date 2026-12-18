/**
 * Khối "Ticket theo dự án và loại yêu cầu" (spec insights-ticket-dashboard §Design 2, 3). Hai phần trong một thẻ:
 * dự án (`ProjectRows`) và top 5 loại yêu cầu (`RequestTypeRows`). Từ `lg` hai phần đứng cạnh nhau như mockup
 * (dự án bên trái ~45%), dưới `lg` xếp chồng. Phần nào `null` (vai chưa khai) thì báo "Chưa cấu hình" ngay ở phần đó.
 */
import { defineMessages, t } from "@/lib/i18n";
import { NotConfigured, OverviewCard } from "@/components/insights/OverviewCard";
import { ProjectRows, ProjectsHeading } from "@/components/insights/ProjectRows";
import { RequestTypeRows, TypesHeading } from "@/components/insights/RequestTypeRows";
import type { Open, PeriodLabels } from "@/components/insights/ProjectsAndTypes.parts";
import type { ProjectCount, RequestTypesBlock } from "@/lib/insightsTicketsApi";

const MSG = defineMessages({
  title: { id: "misc.insights.tickets.projects.title", defaultMessage: "Ticket theo dự án và loại yêu cầu", description: "Tiêu đề khối dự án + loại yêu cầu" },
});

export function ProjectsAndTypes({ projects, types, labels, onOpen }: {
  projects: ProjectCount[] | null;
  types: RequestTypesBlock | null;
  labels: PeriodLabels;
  onOpen: Open;
}) {
  return (
    <OverviewCard title={t(MSG.title)} configured={projects !== null || types !== null} testId="block-projects">
      <div className="grid gap-5 lg:grid-cols-[minmax(0,45fr)_minmax(0,55fr)] lg:gap-8">
        <div className="flex min-w-0 flex-col gap-2" data-testid="projects-part">
          <ProjectsHeading projects={projects} />
          {projects === null ? <NotConfigured /> : <ProjectRows projects={projects} labels={labels} onOpen={onOpen} />}
        </div>
        <div className="flex min-w-0 flex-col gap-2" data-testid="types-part">
          <TypesHeading />
          {types === null ? <NotConfigured /> : <RequestTypeRows block={types} labels={labels} onOpen={onOpen} />}
        </div>
      </div>
    </OverviewCard>
  );
}
