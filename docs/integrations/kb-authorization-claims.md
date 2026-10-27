# KB authorization claims — Cấp 1 / Cấp 2 per department from the identity provider

> ADR-0097 (B, 2026-10-27) · spec `docs/specs/kb-doc-faq-lifecycle.html` D-5 (rev.), D-15,
> R-4, T-12 · code: `services/runtime/knowledge/kb_claims.py` (token),
> `services/runtime/knowledge/kb_directory.py` (no token), gate
> `services/runtime/knowledge/department_access.py`.

AgentOS **holds no authorization data**. Who may act as **Cấp 1** (`author`, "Nhân viên
soạn") or **Cấp 2** (`lead`, "Trưởng bộ phận") for which department is read from the
verified identity token, and — when there is no token (notification recipients) — from
the identity directory. Translating a company's own IAM vocabulary into this contract is
done by **Keycloak / IAM mappers**, never by AgentOS configuration.

What AgentOS *does* keep is business configuration: which category belongs to which
department (`kb_category.owner_department_slug`), the approval chain per category
(ADR-0077), cancel reason codes, thresholds, SLA.

## 1. The contract (applied in this order)

| # | Token content | Result | `GET /kb/me/permissions` `source` |
|---|---|---|---|
| 1 | one or more `groups` entries `kb/<department>/<author\|lead>` (a leading `/` is optional — Keycloak full-path groups emit `/kb/hr/lead`) | that level in that department, for each entry | `groups` |
| 2 | **no** valid `kb/*` group, realm/client role `kb.author` / `kb.lead` (legacy `hr.operator` ≡ author, `hr.lead` ≡ lead) **and** the SSO `departments` claim | that role level in **every** department listed in `departments` | `roles_departments` |
| 3 | anything else | no department level | `none` |

- `<department>` is the department id = `kb_category.owner_department_slug`: English ASCII
  kebab-case (`^[a-z0-9]+(-[a-z0-9]+)*$`, e.g. `hr`, `finance-accounting`). It must be the
  **same id** the IdP uses — the mapper produces it, AgentOS never renames.
- A `kb/*` group that does not match the shape (`kb/HR/lead`, `kb/hr/admin`) grants
  **nothing** and is logged (`kb claims: groups … grant nothing`). Fix it at the IdP.
- Rule 1 wins over rule 2 entirely: a token with any valid `kb/*` group ignores its
  `departments` claim for KB levels.
- Several levels in one department: the highest counts for display; both act.
- **Categories without an owner department** are governed by the role alone. The token's
  role levels are its `kb.*` / legacy roles **plus** every level a `kb/*` group grants — the
  API also adds the matching role (`kb.author` / `kb.lead`) to the principal so that an IdP
  that only pushes groups passes the RBAC permission gate (`auth_claims._derive_kb_level_roles`).
- **`platform.admin`** reads and configures everything, but decides nothing for a
  department where it holds no level (`403 ADMIN_READ_ONLY`, D-15).
- A level in another department ⇒ `403 FORBIDDEN_DEPARTMENT`.
- Changes take effect when a **new token** is issued (sign in again / refresh).

### Offline lookups (no token)

"Who is Cấp 2 of department X" (notification recipients, `kb_notify`) asks the directory
through **one** function, `department_access.level_holders(tenant, department, level)`:

1. members of group `/kb/<department>/<level>`;
2. users holding the level role (`kb.lead` / legacy `hr.lead`; realm role or client role of
   the API audience) whose `departments` **user attribute** lists the department — only if
   they have no `kb/*` group (same precedence as rule 1/2);
3. kept only when the user is **enabled** and sits in the tenant's `/chains/<tenant>` group.

Keycloak lists only **direct** role holders: a level granted through a composite role or a
role-mapped group still works in the token but is not found for notifications — grant the
level by group. Directory failure is **fail-loud**: the notification row ends `failed` with
reason `directory_unavailable` (`agentos_kb_notify_total{outcome="failed"}`, ERROR log); the
Portal still shows the pending work.

**Origin LEAD** (`kb_faq.origin_kind`, owner-lock D-4) does not query anything at generation
time: the uploader's levels are snapshotted from the token **at upload / re-upload**
(`kb_document.uploader_levels`, via `kb_ingest_job.created_by_levels` for a fresh upload).

## 2. Keycloak setup

### Groups (the preferred source)

Create the tree `kb` → `<department>` → `author` / `lead` and put people in the leaf
groups. On kind this is done by `infra/keycloak/provision-kb-groups.py` (step 7b2 of
`install-all.sh`); on a remote realm (ain-dev) run it explicitly — it is plan-only by default
and never removes anything:

```bash
KC_URL=https://<keycloak> python3 infra/keycloak/provision-kb-groups.py \
  --assign hr.operator=kb/hr/author --assign hr.lead=kb/hr/lead            # plan
KC_URL=https://<keycloak> python3 infra/keycloak/provision-kb-groups.py --apply \
  --assign hr.operator=kb/hr/author --assign hr.lead=kb/hr/lead            # write + verify
```

(Admin credentials from `KC_ADMIN_USER` / `KC_ADMIN_PASS` or stdin `user\npass`; realm
defaults to `ain-dev`, any other needs `--allow-realm <same>`.)

### The `groups` claim mapper (full path)

Every human-facing client (`agentos-web`, `agentos-bff`, `rai-cowork`) must emit the
groups claim with **full paths** — the same mapper the tenant uses (`/chains/<tenant>`):

```json
{
  "name": "chain-groups",
  "protocol": "openid-connect",
  "protocolMapper": "oidc-group-membership-mapper",
  "config": {"claim.name": "groups", "full.path": "true",
             "access.token.claim": "true", "id.token.claim": "true",
             "userinfo.token.claim": "true"}
}
```

The realm template ships it on all three; `provision-kb-groups.py` adds it to
`agentos-web` / `rai-cowork` of a live realm when missing (`_chain_groups.HUMAN_CLIENTS`).

### Fallback: roles × `departments`

If the company IAM cannot create groups, grant the realm/client role `kb.author` /
`kb.lead` and map the user's department code into the `departments` claim (already in the
realm template, mapper `departments`):

```json
{
  "name": "departments",
  "protocol": "openid-connect",
  "protocolMapper": "oidc-usermodel-attribute-mapper",
  "config": {"user.attribute": "departments", "claim.name": "departments",
             "jsonType.label": "String", "multivalued": "true",
             "access.token.claim": "true", "userinfo.token.claim": "true"}
}
```

## 3. Mapping a company IAM (brokered identity provider)

The company IdP rarely speaks `kb/<department>/<level>`. Translate **in Keycloak**, at the
identity-provider broker, with *identity provider mappers* (run at every login):

| Company IAM sends | Keycloak IdP mapper | Result in the AgentOS token |
|---|---|---|
| a group / role `HR_KB_MANAGER` | **Advanced Claim to Group** (claim `groups` contains `HR_KB_MANAGER`) → group `/kb/hr/lead` | `groups: ["/kb/hr/lead"]` |
| a group `HR_KB_EDITOR` | **Advanced Claim to Group** → `/kb/hr/author` | `groups: ["/kb/hr/author"]` |
| a claim `jobTitle = "Trưởng phòng"` + `deptCode = "HR"` | **Advanced Claim to Role** (`jobTitle` regex) → role `kb.lead`; **Attribute Importer** `deptCode` → user attribute `departments` (value already the department id, e.g. `hr` — normalise it in the IAM or with a script mapper) | `roles: ["kb.lead"]`, `departments: ["hr"]` (rule 2) |

Example — *Advanced Claim to Group* on the broker `company-sso` (shape for illustration —
verify the mapper type id and config keys against the Keycloak version in use; not
exercised by this repo's tests):

```json
{
  "name": "hr-kb-lead",
  "identityProviderAlias": "company-sso",
  "identityProviderMapper": "oidc-advanced-group-idp-mapper",
  "config": {
    "syncMode": "FORCE",
    "claims": "[{\"key\":\"groups\",\"value\":\"HR_KB_MANAGER\"}]",
    "are.claim.values.regex": "false",
    "group": "/kb/hr/lead"
  }
}
```

Use `syncMode: FORCE` so a change in the company IAM (transfer, resignation) is reapplied
at the next login — AgentOS has nothing to clean up.

## 4. Checking what a person gets

`GET /kb/me/permissions` (permission `kb.read`) — read-only, nothing stored:

```json
{
  "source": "groups",
  "departments": [{"department": "hr", "level": "lead"}],
  "admin_read_only": false,
  "notice": "Quyền Nhân viên soạn / Trưởng bộ phận do SSO/IAM cấp cho tài khoản của anh chị. Muốn thay đổi, liên hệ quản trị định danh (SSO/IAM)."
}
```

`admin_read_only = true` for a `platform.admin` with no KB level anywhere.

## 5. History

The first version of spec D-5 kept a Portal-managed membership table
(`/kb/admin/department-members`). ADR-0097 removed it: the routes are gone, the table is
deprecated (kept, unread, unwritten) until a follow-up drops it.
