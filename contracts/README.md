# contracts/ — one contract, three languages

AgentOS is written in Python, TypeScript and Rust. Every place those three meet
is a chance for them to disagree about a field name, a nullable, or an enum
value — the class of bug where every test passes and the user still cannot use
the feature. This directory removes the chance: the contract is a file here,
and the client code in each language is generated from it.

Source of truth: `contracts/openapi/*.yaml` and `contracts/schemas/*.schema.json`.
Everything under `contracts/generated/` is output — committed so a shape change
is visible in review, never edited by hand.

Background: spec `docs/specs/v3-digital-workforce.html` (R-38, T-34) ·
SDD `docs/design/v3-digital-workforce-sdd.html` ch.11 ·
ADR-0067 (language placement) · ADR-0068 (BFF token-handler).

## Layout

| Path | What it is |
|---|---|
| `openapi/agentos-core.yaml` | Core HTTP API: `/workers`, `/skills`, `/runs`, `/devices`, `/issues`, `/catalog`, `/workflows`, `/skill-types`, `/workforce/org-chart`. |
| `schemas/edge-job.schema.json` | One unit of work sent to a user workstation. |
| `schemas/edge-frame.schema.json` | Every frame on the device channel; references the two schemas below instead of copying them. |
| `schemas/policy-pack.schema.json` | The signed rule set a workstation enforces locally. |
| `schemas/skill-spec.schema.json` | A skill's detailed work — the AgentOS successor of the v2 `agent_spec`. |
| `schemas/bff-frame.schema.json` | The server-sent-event envelope the BFF relays to the browser, unchanged. |
| `generated/ts/` | `openapi.ts` (HTTP) · `schemas.ts` (frames). Consumed by `ui-v2`, the BFF and the extension. |
| `generated/python/` | `openapi_models.py` · `schemas.py`, pydantic v2. Consumed by the core API and the Temporal worker. |
| `generated/rust/schemas.rs` | serde types for the Edge Gateway and the Cowork host. |
| `naming-map.json` | Machine-readable old→new identifier map, written by the naming task. Not an input to codegen. |

## Daily use

```bash
bash scripts/contracts/install.sh   # once per machine — pinned toolchain
make contracts-gen                  # after editing anything in contracts/
make contracts-check                # regenerate, then fail on any diff
```

The rule when a shape changes: **edit the contract first, regenerate, then fix
both sides of the boundary in the same change.** Adding an optional field with a
default is compatible; removing a field or changing its type is not, and all
three languages move together or none do.

## What enforces it

`make contracts-check` regenerates and then runs `git diff --exit-code` over
`contracts/generated/`. It fails if a contract changed without the clients being
regenerated, if a generated file was hand-edited, or if a generated file was
never added to git. It exits `0` in sync, `1` if generation itself failed, `2`
on drift.

Generation also refuses to produce output it cannot vouch for:

- every schema is compiled as JSON Schema before bundling, so a typo fails
  loudly instead of yielding a silently empty type;
- the bundled document is compiled again, which proves every cross-file
  reference resolves;
- the generated TypeScript must pass `tsc --noEmit` under `strict`;
- the generated Python must import *and* construct a model, because pydantic
  only finishes building a model on first use;
- the generated Rust must parse (`rustfmt --check`).

## Why there is a bundle step

`edge-frame` references `edge-job` and `policy-pack` across files on purpose, so
a job and a policy pack each have exactly one definition. But the Rust generator
rejects cross-file references outright, and the three generators resolve them
differently. `scripts/contracts/bundle.mjs` therefore folds the schemas into one
self-contained document and hands that same document to all three, which means
TypeScript, Python and Rust see byte-identical input. The bundle is written to a
gitignored temp path: it is an intermediate, not a deliverable.

Two consequences to keep in mind when editing a schema:

1. **`$defs` keys must be globally unique** across the directory — prefix them
   with the owning contract (`EdgeJobKind`, `PolicyPackGrant`). A collision stops
   the build rather than silently shadowing a type.
2. **The `title` must match the filename** (`edge-job.schema.json` → `EdgeJob`),
   because the title becomes the generated type name in all three languages.
   A mismatch stops the build too — otherwise a reader told to open
   `edge-job.schema.json` would be looking for a type that is called something
   else everywhere in the code.

Avoid a `description` sitting next to a `$ref`: the TypeScript generator treats
that as a new anonymous type and emits a duplicate alias (`EdgeFrameSeq1`). Put
the wording in the parent object's description instead.

## Naming rules encoded here

- **New vocabulary only.** `workers` / `worker_id`, `skills` / `skill_spec`,
  `runs`, `devices` — never `agents` / `agent_id` / `agent_spec` (spec D-4b).
  A run is shown to people as "Ca làm" (EN "Shift"); the machine-readable name
  stays `runs`.
- **No version prefix on paths.** `/workers`, not `/v3/workers`, and no alias.
- **No `/api/` prefix in the path keys.** The ingress rewrites `/api(/|$)(.*)`
  to `/$2`, so a route registered at `/workers` is reached at `/api/workers`.
  That is why `servers.url` is `/api` while the path keys are bare.
- **Wire fields are snake_case**, with no camelCase transform in any client.
- **`tenant_id` is never in a request body or a response.** The server derives
  it from the caller's token.
- **File names are kebab-case**; generated `.py`/`.rs` module files use the
  snake_case their languages require.

## Deliberate limits at this stage

These are scoped gaps, not oversights. Each belongs to a later task that will
extend the files here rather than start a second contract directory.

| Gap | Owner |
|---|---|
| `skill-spec.operations[]` only requires `kind`. The full operation-kind catalogue still lives at `services/runtime/specs/schemas/operation_kinds.schema.json` and stays its single owner until it moves here as one unit. | the task that moves it |
| `policy-pack.rules[]` is an opaque object. The policy DSL's single owner is `templates/_schema/policy-dsl.v1.json`, compiled by `services/runtime/policy_dsl.py`. | the task that moves it |
| `edge-frame.job.evidence_manifest` is loosely typed. Its schema arrives with the Cowork host. | the Cowork host task |
| `DeviceCapability` is a bounded string, not an enum. The approved vocabulary belongs to the edge capability registry, and it is a *different* vocabulary from the edge job `kind` enum. | the edge capability task |
| `/upgrade-proposals` is not in the OpenAPI: no route serves it yet. | the task that builds it |
| `GET /workflows/{wf_id}` and the two `/workflows/{wf_id}/versions*` reads are typed but still `additionalProperties: true`: the routes read rows with `SELECT *`, which echoes `tenant_id` + the raw `definition_json` and grows with every new column. They close once the routes project an explicit column list (TD-0450). | TD-0450 |
| No Rust client is generated from the OpenAPI. The Rust layers speak frames, not the core HTTP API; generating one would be dead code. | — |

## Consuming the Rust types

`generated/rust/schemas.rs` is a plain module, not a crate. The crate that
includes it needs `serde` (with `derive`), `serde_json`, `chrono` (with
`serde`) and `regress` — `chrono` for `format: date-time` fields and `regress`
for compiled `pattern` constraints.
