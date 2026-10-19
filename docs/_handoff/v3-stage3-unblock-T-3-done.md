# v3-stage3-unblock — T-3 (O-2) DONE

> Spec: `docs/specs/v3-stage3-unblock.html` §Design "O-2 · Ghi vào thư mục đã cấp là ghi đã được phép" + §Tasks T-3.
> Source finding: `docs/_handoff/v3-stage2-review-cowork.md` §2 F-1 (P1) → TD-0499 / TD-0543.
> B's answer: câu 2 = **A** ("Không hỏi" — writing into a folder the person granted needs no prompt).
> Branch `feat/v3-golden2-leave-cowork`. **No commit, no push, no deploy, no cluster touched.**
> Every number below is real command output from this machine, 2026-10-18.

## 0. VERDICT — SẴN SÀNG

`write_effects: "grant"` exists end to end (contract → generated clients → server publisher → host
enforcer), `ask` keeps its old meaning, and the three things that must stay shut stayed shut:
a write outside the grants is still `grant_miss`, a symlink out of a granted folder is still refused,
`deny` is still the off switch. 4/4 exit gates pass; 14/14 red-when-removed proofs are RED.

| Gate | Command | Result |
|---|---|---|
| 1 | `cd apps/cowork/src-tauri && cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test` | fmt clean · clippy **0 warnings** · **257 passed, 0 failed, 1 ignored** (baseline 251/0/1 ⇒ **+6**) |
| 2 | `pytest services/tests/test_de_grants.py test_de_gateway_contract.py test_de_enrolment.py -q -n 2` (PG) | **82 passed** (baseline 76 ⇒ **+6**) |
| 3 | `make contracts-gen` ×2 | 2nd run **byte-identical** (sha256 over all of `contracts/generated/`) · `make contracts-check` **OK** when staged |
| 4 | `cd services/edge-gateway && cargo test` | **72 passed, 0 failed** (baseline 72 — unchanged, compiles against the widened enum) |

Wider sweep, to show nothing else leaned on `ask`: `pytest test_de_grants test_de_gateway_contract
test_de_enrolment test_barrier_registry test_intent_plan test_step_vocab test_tb_perm_approvals
test_de_devices_api -n 4` ⇒ **175 passed**.

## 1. §13.1 pre-flight (written before the first line of code)

1. **Harness component** — **Governance** (the policy gate) + **Security** (deny-by-default + signature).
   Not "make the model better"; not a per-case patch: one value in the signed pack and one arm in the
   one decision function.
2. **Read before writing** — `enforcer.rs` (all of `decide` + its 20 tests), `runtime.rs`
   (`execute_inner`, `run_browser_job`, the pinned test), `policy.rs` (`verify_pack`, `apply`,
   `fixtures::pack_body`), `jobs.rs` (`job_request`, `refusal`, `EXTENSION_MISSING`),
   `policy_pack.py` (all), `test_de_grants.py` (all), `policy-pack.schema.json`, all three generated
   outputs, `scripts/contracts/gen.sh`, and the gateway's two consumers (`core.rs`, `channel.rs`).
   Templates copied: `a_write_under_a_deny_policy_is_refused_outright` (host tests),
   `test_changing_the_capabilities_keeps_the_folders` (python tests), `contracts.rs::tests`
   (contract-file-driven drift test).
3. **Canonical path, no second door** — the decision stays in **one** place (`enforcer::decide`); the
   pack is built/signed in **one** place (`policy_pack.build_pack` / `sign_pack`); the shape comes
   **only** from `contracts/` (no hand-written enum on the host — the enforcer now imports the
   generated `PolicyPackApprovalWriteEffects`). No new endpoint, flag, parameter or per-device switch
   (B chose A, not C — so there is deliberately **no** "ask every time" toggle).
4. **Boundary contracts touched** — §3 below, both sides read field by field.
5. **No invented names** — every symbol used was grep/read-confirmed: `PolicyPackApprovalWriteEffects`
   (generated), `EdgeFrameEffect::{Read,Write,Delete,SendExternal}` (generated, 4 variants),
   `PolicyPackGrantMode::ReadWrite`, `jobs::EXTENSION_MISSING`, `PolicyError::{Shape,DEGRADE_REASON}`,
   `policy::fixtures::{pack_body,sign,signing_key,now,far_future}`, `policy::verify_pack`.
6. **No new dependency** — `git diff --stat -- '**/Cargo.toml' '**/Cargo.lock' requirements*.txt
   '**/package.json' '**/package-lock.json'` is **empty**. Tech freshness therefore reduces to the
   spec §Design row already verified 2026-10-18 (tauri 2.12.4, ed25519-dalek 3.0.0 — untouched:
   this slice adds one match arm and uses `serde`/`serde_json`, both already imported in the file
   for exactly this purpose).

## 2. What changed (only the files T-3 was given)

| File | Change | LOC |
|---|---|---|
| `contracts/schemas/policy-pack.schema.json` | `write_effects` enum `["ask","deny"]` → `["ask","deny","grant"]`, **appended** (no reorder ⇒ no churn in generated variants). Description rewritten: the old one claimed "there is no 'auto-approve' value", which would have become a lie. Also one sentence on `PolicyPackGrantMode` — `read_write` is now where write authority comes from. | 172 |
| `contracts/generated/{rust/schemas.rs, python/schemas.py, ts/schemas.ts}` | **machine-written**, `make contracts-gen` only. `Grant` variant + `Display`/`FromStr`/`TryFrom` arms (Rust), `grant = 'grant'` (pydantic `StrEnum`), `"ask" \| "deny" \| "grant"` (TS). | — |
| `services/runtime/devices/policy_pack.py` | `APPROVAL_GRANT = "grant"` (+ `__all__`); `build_pack` publishes `grant` instead of `ask` when the machine holds `file.write`; `deny` unchanged when it does not. Module docstring says why, in the file that makes the decision. | 401→424 (budget 500 ✓) |
| `apps/cowork/src-tauri/src/enforcer.rs` | Module doc table + the safety argument rewritten; `write_effects` arm extracted into a private `decide_effect(request, policy, effect)`; `(Grant, Write) ⇒ Allow`, `(Grant\|Ask, _) ⇒ Ask`, `(Deny, _) ⇒ Deny{write_denied}`. +7 tests. | 871→1142 (see §7) |
| `apps/cowork/src-tauri/src/runtime.rs` | The pinned-defect test rewritten (§4); the stale comment in `execute_inner` ("a write effect needs a person") corrected — a granted write never reaches that branch now. | 1149→1191 |
| `services/tests/test_de_grants.py` | `ask`→`grant` on the existing assertion + **6 new tests** (both directions of the contract boundary). | 334→480 (test budget 800 ✓) |

**Nothing else was touched.** `git status` shows other modified files in `services/api/routes_sessions*.py`
and `services/runtime/ai/*` — those belong to the sibling T-1/T-2/T-5 agents in this stage, and T-3
edited none of them.

### Codegen overlap check (the warning in spec §Tasks, Stage 1) — answered
`scripts/contracts/gen.sh` **does** regenerate the OpenAPI outputs (`contracts/generated/ts/openapi.ts`,
`contracts/generated/python/openapi_models.py`) in the same run as the schema outputs, so the warning is
real. In this run those two files came out **byte-identical** (they are absent from `git diff`) because
nobody had changed `contracts/openapi/agentos-core.yaml` yet. The orchestrator's decision holds:
**T-4 must not edit `contracts/` in Stage 1**; apply T-4's OpenAPI delta at the Stage-1 gate and run
`make contracts-gen` once more there. Running codegen after T-4's YAML edit will also rewrite those two
files — expected, not drift.

## 3. Boundary — both sides read, field by field (§8.5)

| Contract | Side A (read) | Side B (read) | Outcome |
|---|---|---|---|
| schema ↔ Rust type | `policy-pack.schema.json` `$defs.PolicyPackApproval.properties.write_effects.enum` (3 values) | `schemas.rs::PolicyPackApprovalWriteEffects` (`Ask`,`Deny`,`Grant`) | ✅ and **enforced by test**: `enforcer.rs::every_write_effect_the_contract_admits_has_an_answer_here` reads the schema **file** and fails if the generated enum lacks a value *or* if `decide_effect` has no answer for one |
| schema ↔ Python model ↔ server constants | same enum | `schemas.py::WriteEffects` + `policy_pack.APPROVAL_{GRANT,ASK,DENY}` | ✅ `test_the_three_write_effects_are_the_same_three_everywhere` compares all three sets |
| schema ↔ TS | same enum | `schemas.ts::PolicyPackApproval.write_effects` | ✅ regenerated; **no TS consumer reads this field** (grep `write_effects` in `services/ui-v2/src`, `services/bff/src`, `apps/cowork/src` = 0 hits) ⇒ nothing to wire on the FE side |
| server pack ↔ host enforcer | `build_pack` emits `{"allow_vision_fallback":false,"overlay_timeout_s":120,"write_effects":"grant"}` | host fixtures now use **that exact object**, member for member (previously only `write_effects`) | ✅ verified by command, §5 |
| pack ↔ Edge Gateway | `core.rs::DeviceRecord.policy_pack: Option<PolicyPack>` (generated type, `deny_unknown_fields`), forwarded opaquely in `channel.rs::hello_frame` | the same generated type | ✅ gateway never matches on `write_effects`; recompiled + 72 tests green. ⚠️ deployment order, §6 |
| decision ↔ runtime | `enforcer::decide` → `Decision::Allow` | `runtime::execute_inner` (`Ask` ⇒ degrade; `Allow` ⇒ `run_browser_job`) | ✅ `runtime.rs::a_downloading_browser_job_reaches_the_browser_when_the_folder_is_granted` |

**Trace of one value, server → host.** Command-verified in one shot (`AGENTOS_EDGE_SIGNING_KEY`/`KID`
set to the test seeds):

```
1 server builds          : grant            # devices/policy_pack.build_pack(capabilities=[… file.write])
2 contract model parses  : grant            # contracts.generated.python.schemas.PolicyPack
3 signature verifies     : True             # Ed25519 over the canonical body
4 canonical bytes (head) : {"allowlist":{"apps":[],"origins":["https://hoadondientu.gdt.gov.vn"]},"appr …
5 approval in those bytes: True             # "approval":{"allow_vision_fallback":false,"overlay_timeout_s":120,"write_effects":"grant"}
```

Those are the bytes the host hashes and parses; the host side then answers `Allow` for a write inside
the grant (`enforcer.rs`) and `grant_miss` for one outside it (`runtime.rs`, same test). **What this
does NOT prove:** that a file physically lands in MinIO. That needs a browser extension and the kind
cluster — device E2E 2, headed Chromium — which is **T-9 in Stage 4** and was out of scope here
(brief: no deploy, no cluster). Stated rather than implied.

## 4. The pinned defect test, rewritten (as instructed)

`runtime.rs::a_downloading_browser_job_currently_stops_at_the_write_gate`
→ **`a_downloading_browser_job_reaches_the_browser_when_the_folder_is_granted`**

One test, both directions, because they are one rule:

* `download_dir` **inside** the grant ⇒ `degrade_reason == extension_missing`, explicitly
  `!= write_denied`, and a notice is raised. `extension_missing` *is* the proof it cleared the gate:
  there is no browser in a unit test, so reaching the extension dispatch is as far as this level can
  go (the comment in the test says exactly that, and points at device E2E 2 for the rest).
* `download_dir` **outside** every grant ⇒ `degrade_reason == grant_miss`, no notice, bridge never
  connected, `jobs_in_flight` unwound to 0.

## 5. Red-when-removed — proved by command, not promised

Harness: each mutation reverts **one** part of the fix, runs the test that is meant to guard it, then
restores the file. Applying last round's lesson, every Rust run **asserts exactly one test matched**
(`passed+failed == 1`) before believing the colour — and a *failing test* is no longer mistaken for a
build failure (`cargo test` prints `error: test failed` on a red test, so compile failure is detected
by `could not compile`/`error[E` only). Script: `/tmp/t3-red-when-removed.sh` (outside the repo).

| # | Mutation | Test | |
|---|---|---|---|
| M1 | remove the `(Grant, Write) ⇒ Allow` arm (pre-O-2 behaviour) | `enforcer::…::a_write_into_a_granted_folder_runs_when_the_pack_says_grant` | **RED** |
| M1 | " | `enforcer::…::grant_covers_writing_and_nothing_else` | **RED** |
| M1 | " | `enforcer::…::every_write_effect_the_contract_admits_has_an_answer_here` | **RED** |
| M1 | " | `runtime::…::a_downloading_browser_job_reaches_the_browser_when_the_folder_is_granted` | **RED** |
| M2 | remove the write grant-check loop (**gate order** — the whole safety argument) | `enforcer::…::grant_authorises_the_granted_folders_and_not_a_path_outside_them` | **RED** |
| M2 | " | `enforcer::…::a_symlink_out_of_a_granted_folder_is_still_refused_under_grant` | **RED** |
| M2 | " | `enforcer::…::a_write_into_a_read_only_grant_is_denied` | **RED** |
| M2 | " | `runtime::…::a_downloading_browser_job_reaches_the_browser_when_the_folder_is_granted` | **RED** |
| M3 | let `Grant` allow **every** effect (`(Grant, _)`) instead of only `Write` | `enforcer::…::grant_covers_writing_and_nothing_else` | **RED** |
| M4 | compare paths as strings (drop `resolve_for_comparison`) | `enforcer::…::a_symlink_out_of_a_granted_folder_is_still_refused_under_grant` | **RED** |
| M5 | server publishes `ask` again for a write-capable machine | `test_de_grants::test_a_write_capable_machine_is_told_the_grants_are_the_authorisation` | **RED** |
| M5 | " | `test_de_grants::test_changing_the_capabilities_keeps_the_folders` | **RED** |
| M5 | " | `test_de_grants::test_the_published_pack_is_a_shape_the_contract_admits` | **RED** |
| M6 | narrow the contract enum back to `["ask","deny"]` | `enforcer::…::every_write_effect_the_contract_admits_has_an_answer_here` | **RED** |
| M6 | " | `test_de_grants::test_the_three_write_effects_are_the_same_three_everywhere` | **RED** |

Restore verified after every mutation: `git diff --stat` back to the intended 4 files, `cargo test`
back to 233 lib tests passing.

### The two-way compatibility pair the gate asked for

* **Old pack on the new host** — `write_effects: "ask"` still parses and still behaves: all **14**
  `policy::tests::*` run on `fixtures::pack_body`, whose default approval is `{"write_effects":"ask"}`
  (`cargo test --lib policy::` ⇒ 14 passed), plus `enforcer::…::a_write_asks_a_person_and_never_self_approves`
  and the Python `test_a_pack_that_predates_grant_still_parses`.
* **New pack on an old host** — `enforcer::…::a_write_effect_this_host_does_not_know_refuses_the_whole_pack`:
  a value the host cannot parse fails in `verify_pack` as `PolicyError::Shape`, the host then holds no
  pack, and no pack denies everything (`Deny{policy_invalid}`). Fail-closed, never half-applied — which
  is literally what a pre-change Cowork build does when it meets `grant`. Mirrored on the server side by
  `test_a_write_effect_outside_the_contract_is_refused`.

## 6. ⚠️ Deployment order (D must read this — it is not optional)

`grant` is a **widened contract enum**, so an older binary refuses the whole pack rather than ignoring
one member. That is the right failure mode, but it is loud:

1. **Cowork host must be updated before a tenant's packs start saying `grant`.** An old app rejects the
   pack ⇒ `current()` is `None` ⇒ **every** job denies with `policy_invalid`, not just writes.
2. **Edge Gateway must be redeployed too** (`./scripts/deploy-fast.sh edge-gateway`): it deserialises
   the pack into the same generated type (`core.rs::DeviceRecord.policy_pack`). An old gateway binary
   would fail to read the core's device record, so the machine could not connect at all.
3. Core/worker carry the publisher (`./scripts/deploy-fast.sh api worker`). Packs are re-published with
   a new `policy_version` on the next grant/capability change, and the gateway re-pushes on reconnect —
   no migration needed, no backfill: existing `edge_policy_packs` rows keep their `ask`/`deny` and keep
   working.

## 7. Ledger + follow-ups for the orchestrator (files outside T-3's list)

**Close with evidence at T-11** (`docs/techdebt/TECHDEBT.md` — not in T-3's FILES, so not edited here):

| ID | Proposed status |
|---|---|
| **TD-0499** (P1) | `Done` — `write_effects: "grant"` shipped contract→server→host; `runtime.rs` pinned test replaced by `a_downloading_browser_job_reaches_the_browser_when_the_folder_is_granted`; evidence: this handoff §0/§5. The remaining piece of the original note — wiring `approval_request`↔`approval_result` — is **not** part of O-2 and stays open under **TD-0480** (`ask` keeps its meaning precisely so that window is still reachable). |
| **TD-0543** (P1) | `Done` — same change, same evidence (duplicate of TD-0499's F-1). |
| TD-0518 (P3) | still open, and **grew**: `enforcer.rs` 871→**1142** LOC (+271, ~257 of it the new `#[cfg(test)]` tests). Not split here on purpose — `.rs` is not gated by `lint-guardrails.sh`, every file in this crate keeps its tests in-file (`jobs.rs` 1222, `runtime.rs` 1191), and splitting would be a drive-by refactor (§13.2). Worth doing as its own slice. |

**Doc drift this change creates** (all outside T-3's FILES — orchestrator to pick up, probably with T-11):

* `docs/design/v3-digital-workforce-sdd.html:1672` and `…sdd.en.html:1672` — "`approval{write_effects: ask|deny …}`" is now short one value.
* `docs/architecture/_board/v3-digital-workforce/08-security.md:10` — "`write_effects` has no `auto`" is still *true as written* (there is no `auto`, and `grant` authorises nothing the grants do not already cover) but reads as "two values"; worth one clarifying clause.
* `docs/_handoff/v3-stage2-review-cowork.md` §2/§3 — historical record of the defect; **leave as history**, do not rewrite.

**Observation, not a finding** (no action in this slice): `core.rs`'s doc comment says a pack the schema
does not describe is caught there and "`None` then means deny everything". With `#[serde(default)]` on
`Option<PolicyPack>`, a *missing* member defaults to `None`, but a *present but invalid* one fails the
whole `DeviceRecord` deserialisation instead. Still fail-closed, so not a defect — but the comment is
more optimistic than serde is. File is outside T-3's list; flagging for whoever next touches the gateway.

## 8. Scope — ✅ / ❌

| Spec requirement (O-2 / T-3) | TT | Evidence |
|---|---|---|
| New value `write_effects: "grant"` in the policy pack | ✅ | schema + 3 generated clients, `make contracts-check` OK |
| Writing into an already-granted (ReadWrite) folder is permitted | ✅ | `enforcer.rs` `(Grant, Write) ⇒ Allow`; 2 host tests + 1 runtime test; M1 RED |
| Meaning of `ask` unchanged | ✅ | `a_write_asks_a_person_and_never_self_approves` untouched in behaviour; 14 `policy::` tests on `ask` packs green |
| Writing outside the grants is still `grant_miss` | ✅ | `grant_authorises_the_granted_folders_and_not_a_path_outside_them` (outside + traversal + read-only grant) and the runtime test's second half; M2 RED |
| Symlink still blocked | ✅ | `a_symlink_out_of_a_granted_folder_is_still_refused_under_grant` (unix); M2 + M4 RED |
| `deny` still switches writing off | ✅ | `a_write_under_a_deny_policy_is_refused_outright` + `grant_covers_writing_and_nothing_else` (deny over all effects) |
| Pinned test `runtime.rs:1058` updated to the new behaviour | ✅ | §4 |
| Old pack still parses · new pack on old host ⇒ deny (two directions) | ✅ | §5 last block |
| `make contracts-gen` twice byte-identical | ✅ | Gate 3 |
| Edge Gateway still builds and passes | ✅ | Gate 4 (72) |
| **File lands on S3 through a real browser** | ❌ **out of T-3** | device E2E 2 (headed Chromium) = **T-9, Stage 4**; brief forbade deploy/cluster. Not claimed. |

Security: `bash scripts/secret-scan.sh <5 changed files>` ⇒ **BLOCK=0 WARN=0 INFO=1 — CLEAN**
(the single INFO is the pre-existing `credential: link.credential.expose()` field name in `runtime.rs`,
not a literal). `bash scripts/lint-guardrails.sh --staged` over the staged change ⇒ **ALL CLEAN, exit 0**;
the index was restored to empty afterwards (nothing staged, nothing committed).
