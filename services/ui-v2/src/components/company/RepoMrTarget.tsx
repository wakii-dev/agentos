// Copy người dùng qua defineMessages (ADR-0100); branch là dữ liệu để nguyên.
import { defineMessages, t } from "@/lib/i18n";
import { setRepoMrTarget } from "@/lib/orgSettings";

const msgs = defineMessages({
  mrTargetLabel: { id: "shell.orgs.mr-target", defaultMessage: "MR target", description: "Nhãn input MR target branch per repo" },
  mrTargetPlaceholder: { id: "shell.orgs.mr-target-ph", defaultMessage: "branch MR (trống = default)", description: "Placeholder MR target branch" },
  mrTargetHint: { id: "shell.orgs.mr-target-hint", defaultMessage: "Enter để lưu", description: "Gợi ý lưu MR target" },
});

/** (tk_00ce88a6da) Input MR target branch per repo — Enter lưu, trống = default branch remote. */
export function RepoMrTarget({ orgId, repoId, repoName, initial, wrap }: {
  orgId: string;
  repoId: string;
  repoName: string;
  initial?: string;
  wrap: (fn: () => Promise<void>) => Promise<void>;
}) {
  return (
    <span className="mt-1 flex items-center gap-1">
      <input defaultValue={initial ?? ""}
             placeholder={t(msgs.mrTargetPlaceholder)}
             aria-label={`${t(msgs.mrTargetLabel)} ${repoName}`}
             data-testid={`mr-target-${repoId}`}
             className="min-w-0 flex-1 rounded-lg border border-white/10 bg-white/5 px-2 py-1 text-xs bbgo-text"
             onKeyDown={(e) => {
               if (e.key !== "Enter") return;
               const branch = (e.target as HTMLInputElement).value.trim();
               void wrap(async () => {
                 await setRepoMrTarget(orgId, repoId, branch);
                 (e.target as HTMLInputElement).blur();
               });
             }} />
      <span className="bbgo-muted text-[10px]">{t(msgs.mrTargetHint)}</span>
    </span>
  );
}
