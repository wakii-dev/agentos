---
name: agentos-workflow-design
description: For a chain team (FPTShop, Long Châu …) that receives a process request from a requester and must build it on AgentOS. Runs from ANY folder, through the AgentOS API only (needs the agentos-api skill installed next to it and the team's own account profile). It investigates what AgentOS already has (live skill catalog, closest workflows, the workflow's running source), drafts the change, has the AgentOS server check the draft (dry run, writes nothing), and writes a process PLAN page (HTML, from the template in this skill) with the status, flows, what is missing and open questions the user answers on the page. Then it loops on the user's pasted answers until nothing is open, and ends with either a message ready to send to the AgentOS / aegis team (a skill, tool or new workflow is missing) or a prompt ready to paste into an AI agent that builds and tests the process on CI. Use it — not agentos-api alone — whenever a request asks to create, design or change a process, even when it is pasted as a table row of SR/INC codes, steps and systems. Use when the user says "có quy trình mới / yêu cầu mới cần làm trên AgentOS", "thiết kế quy trình", "quy trình này cần gì, thiếu gì", "order team AgentOS/aegis", "sửa bước X của SR-…".
---

# agentos-workflow-design

From a requester's request to a process plan the chain team can act on: what AgentOS can
already do, what must be ordered from the AgentOS / aegis team, and, once nothing is missing,
a prompt for an AI agent to build and test the process on CI.
Spec: `docs/specs/agentos-process-design-skill.html` in the AgentOS repo (#3134).

## Start here: a request always ends round 1 with the plan FILE

When a request arrives (pasted text, a table row of SR/INC codes, steps and systems, or a
ticket), go straight through phase A in ONE turn and write `plan.html`, then send it:

- First decide EDIT or NEW. Run `collect.py` with words of the request (`--q "<code> <name>"`,
  e.g. "SR-12.1 phân quyền nhãn NCC"), then look in `workflows.json` for a workflow whose name
  carries the request's code (SR-12.1, INC-20.1 …):
  - one match ⇒ **edit** it: run `collect.py` again with `--wf-id <that id>`, write the brief
    with `"base": "keep"` and only the steps that change (`after`, `remove`, replaced ids);
  - none ⇒ **new** workflow: a free `wf_id`, the `pack_id` of the closest model workflow;
  - several, or the request says "quy trình mới" while one exists ⇒ draft the most likely
    one and put the choice as the first question on the page.
  The page's "Thay đổi" section then says what changes against the running version (edit) or
  "Quy trình mới" (new).
- Do not stop to ask in chat. Every open choice becomes a question on the page
  (`brief.questions`); the user answers there. The only thing you may ask first is which
  profile (chain account) to use, when more than one exists.
- Something AgentOS cannot do yet (a missing tool, skill, table, workflow) is NOT a reason
  to stop: make it a `need` step with its owner. It shows as an order on the page, and the
  last block becomes the message for the AgentOS / aegis team.
- Never end with only a chat summary. The answer to the user is: the page (sent with
  `SendUserFile` when available, else its path), plus at most five lines saying the status
  and what to do next.
- Write nothing to AgentOS in round 1 (dry runs only).
- **One plan file per design**: `$W/plan.html`. Every later step updates that same file; never
  write a second plan, or copies of the brief or the draft (`brief-r2.json`).

## Install (once per machine)

1. Download the newest `agentos-skills-<version>.zip` from the **Releases** page of the
   AgentOS project on GitLab (Deploy → Releases, the releases named `skills-…`; the AgentOS
   team publishes one with the manual job `release-external-skills`). No checkout of the
   repo is needed. Unzip it into your skills folder, for example `~/.claude/skills/`: it
   holds the two folders **side by side**, `agentos-workflow-design/` (this one) and
   `agentos-api/` (the API client and its safety rules), and a `VERSION` file. Alternatively,
   set `AGENTOS_API_SCRIPT=/path/to/agentos_api.py`. To update, replace both folders with
   those of a newer release, never one alone.
   Kiro reads the same folders from `.kiro/skills/` (workspace) or `~/.kiro/skills/`
   (personal); in the AgentOS repo `.kiro/skills/<name>` links to `.claude/skills/<name>`,
   so there is one copy.
2. Create the account profile of the team as the `agentos-api` skill says
   (`agentos-api/.env.ci` next to its `SKILL.md`, git ignores it, mode 0600;
   `agentos-api/env.example` gives the CI address). On Windows there is no `chmod`: the
   script checks the file's access list instead (only you, SYSTEM and Administrators). Use the CI
   account of the team's own chain: the catalog and every check answer for that account's
   tenant.
   - The account is a **password account on CI**, one per chain, asked from the AgentOS
     team (a company SSO account cannot sign in through the API).
   - To read and to design a NEW workflow, the account needs to see the chain's workflows
     and skills (any operator account does).
   - To change a workflow that already runs, the server checks even the dry run like the
     real edit: the account needs the right to publish workflows (`workflow.publish`) and
     must be the workflow's owner or the tenant admin. Ask the chain's tenant admin for it.
     Without it the plan is still written; it lists the missing right as work for the
     chain's admin.
3. You need `python3` (3.10 or newer). Nothing else is installed. On Windows the command is
   often `python` or `py -3`; the scripts read and print UTF-8 there too.
4. Check: `python3 <skills dir>/agentos-api/scripts/agentos_api.py --whoami` prints the
   account's display name and roles.

Work in any folder. Each design gets its own work folder, `./process-design/<slug>/`.

```bash
P=<skills dir>/agentos-workflow-design/scripts
W=./process-design/<slug>; mkdir -p $W
```

## The workflow

| Phase | What happens | Moves on when |
|---|---|---|
| **A. Điều tra** (investigate; read-only) | Steps 1–4: read what AgentOS has, write the brief, draft, let the server check it. | The server checked the draft. |
| **B. Làm rõ** (clarify; a loop) | Step 5: the plan page. The user answers on the page and pastes the block back; apply, act on it, update the page. | No question is left. |
| **C. Đặt hàng / Dựng** | The page's last block says what to do: send the **message to the AgentOS / aegis team** (something only they can add), or copy the **prompt for an AI agent**: dry run → draft → test runs → check → publish. | The team delivered (run phase A again), or every test run passed and the draft is published. |

Phases A–B write nothing to AgentOS. The only POST is the server's dry run, which writes
nothing. Every real write happens in phase C, done by the agent, which asks the user first
(rules of `agentos-api`).

Never skip B. A question the agent answers alone is a guess. Put every choice the user must
make in `brief.questions`.

## Phase A — Điều tra

**1. Read AgentOS.**

```bash
python3 $P/collect.py --work $W --wf-id <wf_id if it exists> --q "<words of the request>" [--models 5] [--profile ci]
```

This saves, for the profile's tenant:
- `catalog.json`: every published skill by functional category, with its source (general /
  aegis / MCP), systems and tools (read/write), inputs and outputs, `usable`, and blockers that
  name who resolves them; plus the systems.
- `tools.json`: the output fields AgentOS declares for each MCP tool (`<server>.<tool>`).
- `workflows.json`: the workflows the account can see.
- `sources/<wf>.json`: the running source of the target workflow and of the closest model
  workflows.
- `collect.json`: what was read and when, by which tenant and account (a hash, not the
  name), and whether the target exists on CI.

A workflow whose source the account cannot read does not stop the collection. It is listed
in the answer's `unread` with the reason (not published yet, or outside the account's
rights):
- a model workflow: pick another model;
- a sub-process: the plan says it could not be read; do not copy steps from it;
- the target itself: it cannot be edited from this account. Say so in the plan as the first
  question (ask its owner or the tenant admin, or design a new workflow).

`check_api.py` and `check_runs.py` refuse (exit 4) a work folder collected by another
account or tenant: use the same profile, or run `collect.py` again.

**2. Brief.** Turn the request into `$W/brief.json` following `brief.schema.json`:
- Quote the request verbatim in `request`.
- For a change to a workflow that runs (`"base": "keep"`), the shipped name, tenant,
  description, trigger and inputs come from CI; you write only what changes.
- `draft_pack.py` refuses a brief with missing required fields and prints the questions. Ask
  them in one message.

Each step has a `kind`:
- `skill` — a library skill from the catalog (`skill_id` = its `library_id`, with `params`),
  or a step copied from a workflow you collected (`copy_from: "wf_x.step_id"`). Copying is how
  the steps before and after the main part are taken from a model workflow.
- `approval` — a person approves (`approver_role`). Use a role an approval step of a
  workflow you collected already uses. AgentOS enforces only its own roles: a name you make
  up (`region_lead`) passes the dry run, and then anyone who may decide approvals can decide
  this step. The page asks about any other role (`AUTO-ROLE-<step>`); never answer it
  yourself.
- `need` — nothing can do it yet: `need {kind, owner, text}`. `owner` is `agentos` (a skill or
  feature), `mcp_team` (an aegis/MCP tool), `builder` (a platform decision), or the chain's own
  `data_owner`, `business`, `admin`, `devops`, `user`.

**Every conclusion needs a step that produces it.** For each `outcomes[]` entry:
- a step writes the code into its output: name it in `expect` (`<step>.<key>`);
- the conclusion is an approver saying no: set `"ends": "rejected"` and give no `expect`.
  A rejected approval stops the run there; no later step runs, so a step "after the
  rejection" never happens. To do something on a rejection (notify the requester in a
  special way), make it a `need` step.
- The page asks when `expect` names a step the draft does not have, or `ends` is set
  without an approval step (`AUTO-OUTCOME-<code>`), and when the brief adds an approval
  step while no conclusion covers the rejection (`AUTO-REJECT-<step>`).

**A rule changes** (a formula, a condition, a default value): put it in the brief, not only in
the step's `params`.
- `fields`: every tool field the rule relies on (`tool`, `field`) and, in `values`, what each
  value means to the business. `null`, empty and `false` are three different values: ask
  which one means "no information" in round 1. Without `values` the page asks
  (`AUTO-FIELD-…`).
- `rule_cases`: one per branch, `when` (column → value) ⇒ `then` (column → value), on the
  output rows of `step`. Include blank (`"<blank>"` = null, missing or empty text), `false`
  and a code nobody listed. Cover the branches that must NOT change too. Without any, the
  page asks (`AUTO-RULE-<step>`); turn the answer into `rule_cases` for the next round.

**A field the rule needs is not there.** Find where it stops before ordering it:
1. the source system does not return it ⇒ order from that system's team;
2. aegis filters it (`response.select`) ⇒ order from the aegis team;
3. both return it, but `tools.json` does not list it ⇒ AgentOS drops it at run time: order
   from the AgentOS team. `check_api.py` reports this one from `fields`.

Shaping steps:
- A copied or replaced step may override `params`, `inputs`, `for_each` and `guard`.
- A step copied from another workflow often reads that workflow's steps. Map them with
  `"rename": {"old_step": "new_step"}`. The draft refuses a step that reads a step it does not
  have, and refuses removing a step another step reads.
- A copied step waits on what its source step waits on, unless the brief gives `depends_on`.
- With `"base": "keep"`:
  - a step with the id of a running step replaces it;
  - a new id is added after the step named in `after`;
  - `remove: [ids]` drops steps;
  - an input with a running name replaces it, and a new name adds one.

Find skills and models:

```bash
python3 $P/similar.py --api $W skills --q "<việc của bước>" --ci-catalog $W/catalog.json
python3 $P/similar.py --api $W workflows --brief $W/brief.json   # a brief still being written is enough
```

A skill that the catalog says is **not usable** can still go into the draft. Its blockers
become orders: "admin" means the chain's AgentOS admin, "mcp_team" means aegis.

**Patterns by kind of work** (reuse these before writing a `need` step). The workflow ids
below are those of the **fptshop** tenant, as examples. Each chain has its own: look for the
same job in YOUR `workflows.json` (`similar.py … workflows`), and use only a workflow that
is listed there and that `collect.py` could read. When your tenant has none, make the step a
`need` (owner `agentos`). A workflow's state can change between two collections; trust the
latest `collect.json`.

| Job | Use |
|---|---|
| Send an email that a person approves first, then wait for the reply | `workflow_handoff` to `wf_mail_send` (approval before sending). Read the reply in `wf_ams_sr_data_export_mail_result`. Model: `wf_ams_sr_20_1` `s03a_mail` → `s03c_mail_send`. **Not** `mcp_mail_send_mail`, which sends at once without approval. |
| Write the conclusion on the Jira ticket (PL, team, comment) | `workflow_handoff` to `wf_ams_w1_02` |
| Reply to the requester, or ask for missing information | `workflow_handoff` to `wf_ams_w1_04` |
| Check the ticket has the required information (AMS) | `ticket_agent_comments` + `ams_ticket_required_check`, as in SR-22.1 `s00r_*` |
| Derive columns / look up a table / reach a conclusion from a rule table / evidence image | `column_derive` / `table_lookup` / `rule_table_decision` / `table_evidence_image` |

**3. Draft.**

```bash
python3 $P/draft_pack.py --api $W --brief $W/brief.json --out $W/pack.json
```

The draft keeps the running source as it is and replaces or adds only what the brief says.

**4. Let the server check it.**

```bash
python3 $P/check_api.py --work $W --brief $W/brief.json --draft $W/pack.json
```

`POST /workflows/<wf>.<tenant>/source-edits` (a workflow on CI) or
`POST /workflows/source-creates` (a new one, compiled against the brief's `pack_id`) with
`dry_run: true` (always sent with `publish: false`) compiles the draft exactly like a pack
install and **writes nothing**. A refusal names the reason: a skill, table or tool that does
not exist, or a wrong parameter. Fix the brief, or make that step a `need`.
- When the server could not judge the draft, the plan says whose work it is, and it is never
  an order to the AgentOS team: the account lacks the right (HTTP 401/403) ⇒ the chain's
  tenant admin; the profile cannot sign in, the `agentos-api` gate refused, or the server
  was not reached ⇒ the person running the skill. Fix it and run step 4 again.
- The diff of an accepted dry run is kept for the plan and the prompt.
- Publishing binds every `${table.*}` to the newest table version. The plan names the steps
  that change only because of that.
- A new workflow: the create dry run says the id it will get and the steps that need an
  approver. An unknown pack or a taken id is a refusal with its reason.

## Phase B — Làm rõ (a loop of rounds)

**5. Plan page** — the same command the first time and after every step.

```bash
python3 $P/gen_plan.py --work $W --brief $W/brief.json --draft $W/pack.json --note "<what was just done>"
# → {"plan": …/plan.html, "round": N,
#    "status": "clarify"|"wait_capability"|"wait_data"|"wait_decision"|"ready"|"published",
#    "next": "answers"|"team"|"prompt"|"publish"|"done", "open_questions": k, …}
```

It updates `$W/plan.html` in place and counts the rounds itself. `--note` (short, in
Vietnamese, no personal data) goes to the top of the page and to its log, "Nhật ký cập
nhật". It refuses to overwrite a file that is not this design's plan.

The page is built from `templates/plan.html`. It has:
- the overall **status**: Cần làm rõ thêm · Đợi thêm skill/tool · Đợi dữ liệu / cấu hình ·
  Đợi nghiệp vụ / B quyết định · Có thể làm ngay;
- the phases, and the figures;
- the request;
- the server's check;
- the **flows**: the main flow, plus one compact flow per sub-process it hands over to.
  Runs of internal steps, or of calls to one system, are grouped into one node;
- the **orders** (new gaps), with folded parts for what CI already confirmed;
- the **open questions** as cards the user answers on the page. Each outcome needs a test
  case: `test_inputs` (the run form's inputs) and `expect` (`<step id>.<output key>…`, where
  the run shows its conclusion). Without one, the page asks `AUTO-TEST-<code>`. Suggest
  inputs from earlier runs of the model workflows
  (`agentos_api.py GET /runs --query workflow_id=<wf>.<tenant> --query page_size=5`); the
  user chooses;
- **Luật cần đúng** (when the brief has `rule_cases`): each case, and what the test runs
  showed: Đạt, Không đạt, or Chưa gặp (no real row like that, so not proven);
- **Chạy thử** (once `check_runs.py` has run): per conclusion, what the test run gave,
  passed or not, the failed step, and the differences from the running version
  (`compare_runs.py`);
- at the bottom, the **next step** to copy.

Send the page to the user (`SendUserFile` when the session has it; otherwise give the path).
Then **wait**. Do not update the page while the user is answering it: a reload loses the
answers not copied yet. After an update, tell the user to reload the page they have open.

**5b. Answers.** The user pastes the block from the bottom of the page.

```bash
python3 $P/apply_answers.py --brief $W/brief.json --spec $W/plan.html --answers - <<'TXT'
<the pasted text>
TXT
```

Saving the answers is not a result the user can see. In this same turn, act on them,
update the page and send it. A `warning` in the script's answer means the block was copied
from an older update of the page: check that the answers still fit.

Act on each answer in the brief (a missing system becomes a `need` step; an
`AUTO-TEST-<code>` answer becomes that outcome's `test_inputs` and `expect`, and so on). Rerun
steps 3–4 if steps changed, then update the page (step 5).

## Phase C — the last block of the page

- **Trả lời để dán lại chat**: questions are still open, so phase B continues.
- **Tin nhắn gửi team AgentOS / aegis**: something only the platform teams can add (a skill,
  an aegis tool, a new workflow, a platform decision).
  - The user sends the message (Fchat, mail) **with the plan file attached**: the message
    names the file, never a path on the sender's machine.
  - Work the chain does itself (table data, admin settings, a PAT) is listed separately and not
    sent.
  - When the team says it is done, run phase A again.
- **Prompt cho agent dựng & test**: nothing is missing. The user pastes it into an agent that
  has `agentos-api`. Nothing goes live untested; every write waits for the user's yes. After
  2, 4 and 5 run `gen_plan.py` again (step 5 of phase B), so the one page shows where the
  work is:
  1. **Dry run** again (`source-creates` for a new workflow, `source-edits` for one on CI).
  2. **Draft**: the same call with `dry_run: false, publish: false`. Keep its `version_id`.
  3. **Test runs**: `check_runs.py --work $W --brief $W/brief.json --version-id <v>` prints
     the planned runs; with `--yes` it starts one run per outcome pinned to that draft and
     waits (`--timeout`).
     - Some processes only start from a company account (HTTP 409 "chỉ nhận yêu cầu từ tài
       khoản công ty"). Never pick someone's account: ask who will run it. That person
       starts the same body (workflow, inputs, `workflow_version_id` = the draft); check the
       run with `--run <outcome>=<run_id>`, which starts nothing. When an earlier run of the
       workflow came from a company account, ask this in round 1.
     - A run that waits for an approver stops the wait and is listed in `pending_approvals`.
       The user decides in the Portal, then the run is checked again with `--run`:
       - the case of a conclusion with `"ends": "rejected"`: reject it. The case passes when
         the run ends rejected; nothing after the approval ran, so nothing was written.
       - any other case: approve it only when no later step writes to a real system. When
         one does, ask the user: approve on a CI test system, or leave that case unrun.
       - A run an approver rejected is a passing test run for the server too: a draft
         whose only clean test is the rejection can be published without `force`. The
         publish answer names those runs in `test_runs_rejected`; tell the user that the
         steps after the approval were then never run on CI.
     - Editing a running workflow: **compare** a run of each version with the same inputs,
       `compare_runs.py --old <run> --new <run> --step <changed step> --key <row id column>
       --work $W`. A difference you did not mean: stop and ask. `--show <column>` prints
       values, so only for columns without personal data.
  4. **Check**: `runs-check.json`. A case passes when the run `succeeded`, its `outcome` is
     `completed`, and the value at `expect` equals the outcome code. Runs carry no generic
     conclusion field, so `expect` names it. `rules` holds the rule cases: `fail` blocks;
     `not_seen` does not, but it is NOT proof: tell the user, try another period, or let
     them accept it. Any failure: stop, fix, back to 2.
  5. **Publish**: `POST /workflows/<id>/publish --query version_id=<v>`. The server refuses
     (409 `no_passing_test_run`) without a passing run of that exact draft (succeeded, and
     completed or rejected by an approver). The refusal says what to do: `next` is
     `start_test_run`, `decide_approval` (a run waits for an approver: the user approves or
     rejects it in the Portal), `wait` (a run has not finished) or `fix_and_rerun`, and
     `test_runs` lists the draft's runs. Do that, then publish again. `force=true` +
     `reason` only on the user's explicit decision that no test can run on CI. Save the
     server's answer as `$W/published.json` and update the page: it then says the version is
     live. Do not run `draft_pack.py` or `check_api.py` in between: that starts a new change.
  6. **Close**: read the workflow again (the live version), list the approvals the test runs
     left open and ask before rejecting them, and report: live version and the one before
     it, rule cases no real row reached, what is left. A workflow that belongs to a repo
     pack: say now that the change is on CI only, and needs an MR of the AgentOS team before
     UAT/prod.
- **Prompt cho agent: đưa bản nháp lên chạy thật**: every test run passed (the page
  updated after step 4); only steps 5 and 6 are left.

`source-creates` and `publish` need the `agentos-api` allowlist of #3182 stage 2.

## Optional: inside an AgentOS repo checkout (AgentOS team)

When the current folder is the AgentOS repo, `--repo .` replaces `--api $W`. The repo's own
checks are then also available:

```bash
$PY scripts/pack_lint.py <pack> --json
$PY scripts/wf_readiness.py --pack <pack> --workflow <wf> --json
python3 $P/gen_spec.py --repo . --brief … --readiness …
```

`gen_spec.py` writes the G1 spec of the repo (`docs/specs/`). Use it to copy a process built
on CI back into its pack, with an MR. Chain teams never need this part.

## Rules

- Read-only until phase C. Every write is done by the agent with the prompt, after the
  user's yes. A dry run is the only POST the scripts send, and it writes nothing;
  `check_runs.py --yes` (test runs of a draft) is the one exception, run by the agent after
  the user's yes.
- Never invent a skill, table, tool, field or input. What does not exist becomes a `need`
  step with an owner, and that becomes an order.
- The catalog and every check answer for the profile's tenant. Use the account of the
  chain the process runs for.
- No secrets, internal hosts or personal email addresses in the brief, the plan or chat.
  Never read the agentos-api profile (`.env.*` of that skill, `~/.config/agentos-api/*`).
- Personal data: the request is quoted on the page and in the message with e-mail
  addresses, phone numbers and citizen ids masked by the scripts. Names of people are not
  masked: when the request names a person, replace the name with the role ("trưởng vùng")
  in `request` before writing the brief. An error of a refused right is never copied to the
  page (it can name an account).
- The plan page stores nothing and sends nothing. It is not an approval.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | `check_runs.py`: a test run or a rule case did not pass (see `runs-check.json`) |
| 4 | bad brief (the questions are printed), unknown reference, dangling dependency, the API refused or failed (the reason is printed), the profile is not the account that ran `collect.py`, `plan.html` is not this design's plan; `apply_answers`: no block, another slug, a question not asked; `check_runs --run`: the run is not of this draft or has other inputs; `compare_runs`: rows cannot be paired |
