// Org settings API client — autonomy mode + MR target per repo.
// Tách khỏi session.ts cho đúng 500-LOC guardrail (tk_36db086ca2, tk_00ce88a6da).
const API_BASE = "/api";

/** (tk_36db086ca2) Bật/tắt autonomy mode — opt-in bỏ qua approve gate, owner org duy nhất. */
export async function setOrgAutonomy(orgId: string, enabled: boolean): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/autonomy`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ enabled }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `org autonomy ${res.status}`);
  }
}

/** (tk_00ce88a6da) Đặt branch MR target per repo — rỗng = default branch remote. */
export async function setRepoMrTarget(orgId: string, repoId: string, branch: string): Promise<void> {
  const res = await fetch(`${API_BASE}/orgs/${orgId}/repos/${repoId}/mr-target`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    credentials: "include",
    body: JSON.stringify({ branch }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail ?? `mr target ${res.status}`);
  }
}
