# Prompt Template: Large Plan Execution

> Include template này vào prompt khi cần execute 1 plan lớn (>7 deliverables hoặc có dependency chain).
> Output: file `.md` tại `docs/_handoff/` chứa prompt cho orchestrator chạy.

---

## Instructions cho AI

Khi nhận prompt có include template này, thực hiện:

1. **Đọc plan document** được chỉ định
2. **Phân tích dependencies** giữa các deliverables
3. **Tách thành stages** theo rules bên dưới
4. **Tạo file prompt** tại `docs/_handoff/{feature-name}.md` — file này CHỈ chứa prompt text, không chứa code
5. **KHÔNG implement** — chỉ tạo prompt file. User sẽ chạy prompt đó sau.

---

## Rules tách stage

| Rule | Giải thích |
|------|-----------|
| ≤ 5 deliverables / sub-agent | Quá 5 → context overflow, agent không hoàn thành |
| ≤ 2 sub-agents / stage | Parallel trong stage OK, nhưng quá nhiều agents → context của orchestrator bị đầy |
| Dependency → tách stage | Nếu D7 depends on D6 → D6 ở stage trước, D7 ở stage sau |
| Mỗi stage có exit gate | Điều kiện verify được bằng command (test/grep/build/curl), không cần human judgment |
| Handoff file giữa stages | Stage N ghi `docs/_handoff/stage-N-done.md`, Stage N+1 đọc file đó |

---

## Format của prompt file output

```markdown
# [Feature Name] — Execution Prompt

> Auto-generated from plan: [path to plan]
> Stages: [N] | Total deliverables: [M]

## TASK
[1–2 câu từ plan]

## WORKING DIR
`[absolute path]`

## CONTEXT (≤ 5 dòng)
[Chỉ info cần để code — không giải thích history/background dài]

## CONSTRAINTS
[Copy từ plan — conventions, backward compat, test requirements]

## EXECUTION — [N]-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: [Tên ngắn]
**Sub-agents**: [số] parallel
- Agent 1 ([role]): [D1, D2, ...] — [mô tả 1 dòng]
- Agent 2 ([role]): [D3, D4, ...] — [mô tả 1 dòng]

**Key files to read** (agent tự đọc, không paste vào prompt):
- `path/to/relevant/file1`
- `path/to/relevant/file2`

**Exit gate** (verify ALL trước khi sang stage sau):
- [ ] [điều kiện verify bằng command]
- [ ] [điều kiện verify bằng command]
- [ ] All tests pass

**Handoff**: Ghi vào `docs/_handoff/stage-1-done.md`:
- Files created/modified (list paths)
- API contracts confirmed (endpoints + response shape)
- Test count after stage

---

### Stage 2: [Tên ngắn]
**Reads**: `docs/_handoff/stage-1-done.md`
**Assumes done** (không re-implement):
- [bullet list những gì Stage 1 đã làm]

**Sub-agents**: [số] parallel
- Agent 1 ([role]): [D5, D6, ...] — [mô tả 1 dòng]

**Key files to read**:
- `path/to/file`

**Exit gate**:
- [ ] [điều kiện]
- [ ] All tests pass

**Handoff**: `docs/_handoff/stage-2-done.md`

---

### Stage N: [Tên] + Senior Review
**Reads**: `docs/_handoff/stage-{N-1}-done.md`
...

**Exit gate**:
- [ ] [điều kiện cuối]
- [ ] All tests pass
- [ ] Senior review: 0 P0–P1 findings

---

## ORCHESTRATOR INSTRUCTIONS

1. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
2. Sau khi sub-agents return → verify exit gate (chạy test/grep/build trực tiếp)
3. Nếu exit gate PASS → ghi handoff file → proceed Stage 2
4. Nếu exit gate FAIL → fix ngay trong context hiện tại, re-verify, KHÔNG skip
5. Lặp cho đến hết stages
6. Stage cuối: include senior review trong sub-agent prompt (theo workflow §5)
7. Final verify: check ALL exit criteria từ plan document gốc

## ERROR RECOVERY
- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed

## FINAL EXIT CRITERIA
[Copy nguyên văn từ plan document — đây là source of truth]
```

---

## Platform-specific: Orchestrator Instructions

Template output sẽ có section `ORCHESTRATOR INSTRUCTIONS` khác nhau tuỳ platform.
Khi tạo prompt, AI chọn variant phù hợp dựa trên platform user đang dùng.

### Variant A: Kiro CLI (có sub-agent tool)

```markdown
## ORCHESTRATOR INSTRUCTIONS
1. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
2. Verify exit gate (chạy test/grep/build)
3. PASS → ghi handoff file → proceed Stage 2
4. FAIL → fix trong context, re-verify, KHÔNG skip
5. Lặp cho đến hết stages
```

### Variant B: Cursor / Windsurf / Cline (có file access, không có sub-agent)

```markdown
## ORCHESTRATOR INSTRUCTIONS
1. Implement Stage 1 trực tiếp (tất cả deliverables trong stage, parallel nếu independent)
2. Sau khi xong → verify exit gate (run tests, grep, build)
3. PASS → tạo file `docs/_handoff/stage-1-done.md` ghi kết quả → proceed Stage 2
4. FAIL → fix trước khi proceed
5. ⚠️ Nếu context gần limit → DỪNG, ghi progress vào handoff file, báo user:
   "Stage [N] done. Resume bằng cách paste Stage [N+1] prompt trong session mới."
6. Lặp cho đến hết stages hoặc hết context
```

### Variant C: Claude API / ChatGPT / Manual (không có file access)

```markdown
## ORCHESTRATOR INSTRUCTIONS
> User tự làm orchestrator. AI chỉ implement 1 stage per session.

Cho mỗi session:
1. User paste: "Implement Stage [N]" + nội dung stage đó + handoff file từ stage trước
2. AI implement + output code (user tự apply vào codebase)
3. AI output handoff summary cuối session
4. User verify exit gate manually → paste handoff vào session tiếp theo
```

---

## Ví dụ cách dùng

### Kiro CLI
```
Đọc plan tại docs/plans/my-feature-plan.html và tạo execution prompt.

@include docs/_handoff/PROMPT_TEMPLATE.md
```

### Cursor / Windsurf
Mở file `docs/_handoff/PROMPT_TEMPLATE.md` trong context, rồi prompt:
```
Đọc plan tại docs/plans/my-feature-plan.html và tạo execution prompt.
Dùng Variant B (no sub-agent).
```

### Claude / ChatGPT (manual)
Copy nội dung template vào system prompt hoặc đầu conversation, rồi:
```
Đọc plan (paste nội dung plan vào đây) và tạo execution prompt.
Dùng Variant C (manual orchestration).
```

---

AI sẽ:
1. Đọc plan
2. Tách stages theo rules
3. Tạo `docs/_handoff/{feature-name}.md` chứa prompt (hoặc output trực tiếp nếu không có file access)
4. User review prompt → chạy trong session mới (hoặc cùng session nếu scope đủ nhỏ)
