# F3 [P1] — `awaiting_login` đi hết biên tới contracts + Cowork + Portal — handoff

> Nguồn: `docs/_handoff/v3-stage2-review-perm-byot.md` §1 **F3** + §7.1 (ledger) · `docs/_handoff/v3-stage2-regressions-done.md` §G2 (`PARKED_RUN_PHASES`)
> Spec: `docs/specs/v3-teach-byot.html` **O-5** (*"thiếu phiên/token ⇒ trạng thái `awaiting_login` (degrade-to-resolvable), **thông báo Portal + Cowork**, tiếp tục bằng signal"*) · AD-4
> Nhánh `feat/v3-golden2-leave-cowork` · **KHÔNG commit, KHÔNG push, KHÔNG deploy, KHÔNG chạm cụm kind** (đã giữ đúng)
> Trạng thái: **XONG** — vốn từ đi hết 3 ngôn ngữ + 2 client, 28 test mới, 7 thực nghiệm đỏ-khi-gỡ đều chứng minh được

## 0. Kết quả một dòng

| | |
|---|---|
| Nguồn hợp đồng đã sửa | **2** — `contracts/openapi/agentos-core.yaml` (`RunStatus`) · `contracts/schemas/chat-card.schema.json` (**re-dump** từ chủ Python, không sửa tay) |
| Client sinh lại bằng codegen | **5 file / 3 ngôn ngữ** — `make contracts-gen` (không sửa tay file nào trong `contracts/generated/`) |
| Consumer đã sửa | **7** — Cowork: `cards.ts` · `runStatus.ts` · `CardView.tsx` · `useCoworkChat.ts` · Portal: `labels.ts` · `types.ts` · `Runs.tsx` |
| Consumer xác nhận KHÔNG cần sửa | **3** — `services/bff/src/**` (0 allowlist trạng thái) · `apps/cowork-extension/**` (chỉ README) · `services/edge-gateway/**` (không đọc thẻ chat) |
| Test mới | **28** — Python 11 · Cowork vitest 11+1 · Portal vitest 10 (2 file mới) · Rust 3 |
| Đỏ-khi-gỡ | **7/7 thực nghiệm chứng minh**, mọi file phục hồi **byte-identical** (`cmp -s`) — §5 |
| Cổng | codegen idempotent ✅ · `check:fe` CLEAN · ui-v2 **33 đỏ = baseline, KHÔNG tăng** · cowork 83 passed + tsc CLEAN · cargo cowork 251 + edge 72 passed, fmt/clippy CLEAN · bff 114 passed · guardrails PASSED WITH WARNINGS (0 BLOCKED) · secret-scan CLEAN |
| Drift check §13.4 | **sạch** — đúng 20 file đổi, không thêm file nào (§7) |
| Cần B / lát sau | **2** ledger + 1 ghi chú `make contracts-check` không thể xanh trong worktree này (§8) |

---

## 1. Grep toàn repo — mọi nơi tiêu thụ vốn từ trạng thái ca làm

Mốc tìm: `awaiting_approval|awaiting_login` (+ `isWaitingForPerson`, `RUN_PHASES`, `runStatusLabel`, `ChatCardPhase`) trên `contracts/**`, `apps/cowork/**`, `apps/cowork-extension/**`, `services/ui-v2/src/**`, `services/bff/src/**`.

### 1.1 `contracts/**` — nguồn + sinh ra

| Nơi | Trước | Sau | Cách sửa |
|---|---|---|---|
| `contracts/openapi/agentos-core.yaml:1973` `RunStatus.enum` | 7 giá trị, thiếu `awaiting_login` | **8** + description nêu "parked ≠ terminal" | sửa tay (đây là nguồn) |
| `contracts/schemas/chat-card.schema.json:460` `run_status.phase` | 7 giá trị | **8** | **re-dump** từ `ai/chat_card_schema.chat_card_schema()` |
| `contracts/generated/ts/openapi.ts:1947` `RunStatus` | 7 | 8 | `make contracts-gen` |
| `contracts/generated/ts/schemas.ts:121` `ChatCard…phase` | 7 | 8 | `make contracts-gen` |
| `contracts/generated/python/openapi_models.py:103` `RunStatus` | 7 | 8 | `make contracts-gen` |
| `contracts/generated/python/schemas.py:250` `Phase` | 7 | 8 | `make contracts-gen` |
| `contracts/generated/rust/schemas.rs:798` `ChatCardPhase` | 7 biến thể | **8** (`AwaitingLogin` + `serde(rename)` + `Display` + `FromStr`) | `make contracts-gen` |

> **Phát hiện quan trọng (đổi cách sửa):** `chat-card.schema.json` **không phải file viết tay** — nó là bản **dump** của `services/runtime/ai/chat_card_schema.py::chat_card_schema()` (handoff `v3-golden2-leave-chat-done.md` §181–182). Đã chứng minh: dump hiện tại so với file committed lệch **đúng 1 dòng** (`"awaiting_login",`), mọi byte khác giống hệt. Vậy nửa chat-card của F3 **không cần sửa tay một ký tự nào** — chỉ cần chạy lại dump. Sửa tay JSON sẽ là mở đường thứ hai cạnh chủ Python (§13.1.3).

### 1.2 `apps/cowork/**`

| Nơi | Vấn đề thật | Sửa |
|---|---|---|
| `src/cards.ts:22` `RUN_PHASES` | thiếu `awaiting_login` ⇒ `isChatCard` (dòng 223) **trả `false`** ⇒ `renderCard` bỏ thẻ ⇒ người phải đăng nhập là người **duy nhất không được thông báo**. Đây là chỗ lỗi thật sự bật ở Cowork | ⊕ `awaiting_login` + docstring nêu hệ quả |
| `src/runStatus.ts:30` `isWaitingForPerson` | `phase === "awaiting_approval"` — **bản sao của chính cái một-giá-trị** mà backend vừa bỏ bằng `PARKED_RUN_PHASES` | đổi thành **tập** `PARKED_PHASES` (phản chiếu `chat_card_schema.PARKED_RUN_PHASES`) |
| `src/runStatus.ts:34` `phaseLabel` | `switch` không có nhánh ⇒ trả `undefined` ⇒ nhãn rỗng | ⊕ `"Chờ anh chị đăng nhập"` |
| `src/ui/useCoworkChat.ts:106` | copy **cứng** "Đã gửi cho quản lý duyệt…" cho MỌI park state ⇒ park vì thiếu đăng nhập lại báo "đã gửi quản lý duyệt" (sai hẳn việc người dùng phải làm) | thêm `parkedNotice(phase)` ở `runStatus.ts` (chủ của copy phase) |
| `src/ui/CardView.tsx:14` `PHASE_TONE` | `Record<phase,…>` **toàn phần** ⇒ thiếu khoá = lỗi biên dịch (đã là cổng tốt) | ⊕ `awaiting_login` (warn tone) |
| `src/ui/CardView.tsx:29` `PhaseIcon` | so 2 giá trị rời `awaiting_approval \|\| degraded` | dùng `isWaitingForPerson(phase)` ⇒ park state mới tự có icon pause |
| `src-tauri/src/**` | **0 nơi** đọc thẻ chat (host relay raw text, webview là parser duy nhất — `lib.rs:17`, `chat.rs:4`); `contracts.rs` chỉ re-export type Edge/Policy | thêm `#[cfg(test)]` pin `ChatCardPhase` theo file hợp đồng |
| `e2e/golden2.spec.ts:188` | `toHaveAttribute("data-phase", /awaiting_approval\|running\|pending/)` | **CỐ Ý KHÔNG sửa** — thêm `awaiting_login` vào regex sẽ **nới assertion** của lane duyệt (§13.3.4): một ca làm đỗ vì thiếu phiên sẽ được tính là "đi tới duyệt" |

> **Đính chính F3 (có bằng chứng):** report ghi *"Rust generated `ChatCardPhase` không có biến thể (deserialize lỗi ⇒ thẻ ca làm đỗ không hiện ở Cowork)"*. Đã grep `ChatCard` trên toàn bộ `*.rs`: chỉ xuất hiện trong **file generated** và (nay) trong test mới của tôi; `chat_card` chỉ là field của struct **index** `AgentosContracts` do bundler sinh, không ai deserialize. Đường thẻ chat ở Cowork là **TypeScript**. ⇒ Khoảng trống Rust là **tiềm ẩn** (sẽ bật ở consumer Rust đầu tiên), còn thẻ bị **bỏ im lặng** ở Cowork là do `isChatCard` trong `cards.ts`. Hai vế đều đã đóng; chỉ khác chỗ "nó bật ở đâu hôm nay".

### 1.3 `services/ui-v2/src/**`

| Nơi | Vấn đề thật | Sửa |
|---|---|---|
| `pages/Runs.tsx:58` | tab chờ lọc bằng danh sách chép tay `["pending","awaiting_approval","queued"]` ⇒ ca làm đỗ **không ở đúng tab người dùng sẽ tìm** | gọi `isWaitingRunStatus(r.status)` (một tập dùng chung) |
| `pages/Runs.tsx:16` `TAB_LABEL.pending` | nhãn `"Chờ duyệt"` — sai sau khi tab giữ 2 lý do chờ | → `"Đang chờ"` |
| `lib/labels.ts:10` `RUN_STATUS` | map thiếu **4** giá trị v3 (`pending`, `awaiting_approval`, `awaiting_login`, `degraded`) ⇒ nhánh fallback hiện **nguyên chuỗi máy** trên Badge | phủ ĐỦ vốn từ + thêm `PARKED_RUN_STATUSES` / `WAITING_RUN_STATUSES` / `isWaitingRunStatus` |
| `lib/types.ts:35` `RunStatus` | union chỉ liệt kê giá trị **v2** (`queued`/`success`…) | ⊕ vốn từ v3 (ghi chú: `\| string` giữ nguyên nên không có cổng biên dịch — cổng thật là `labels.test.ts`) |
| `pages/Workflows.tsx:28`, `pages/RunResult.tsx:27` | chỉ gọi `runStatusLabel` | **không sửa** — đã hưởng bản sửa tập trung ở `labels.ts` |

### 1.4 Xác nhận KHÔNG cần sửa

* `services/bff/src/**` — grep `awaiting_approval|RunStatus|run_status|ChatCardPhase`: **0 match**. BFF là pipe, không có allowlist trạng thái. (`npm run check` vẫn chạy vì BFF re-export type TS sinh ra: 114 passed.)
* `apps/cowork-extension/**` — chỉ `README.md` nhắc `awaiting_login`; không có code tiêu thụ (và `docs/**`/README ngoài FILES).
* `services/edge-gateway/**` — include **cùng** `schemas.rs` nên vẫn chạy cổng Rust của nó (72 passed), nhưng không đọc thẻ chat.

---

## 2. File đã sửa (20 — mỗi file trace về F3)

| File | Loại | Ghi chú | LOC |
|---|---|---|---|
| `contracts/openapi/agentos-core.yaml` | nguồn | `RunStatus` ⊕ `awaiting_login` + description; **1/9 hunk** của diff là của tôi (phần còn lại là lát trước, chưa commit) | — |
| `contracts/schemas/chat-card.schema.json` | nguồn (dump) | re-dump từ chủ Python ⇒ `+1` dòng | — |
| `contracts/generated/ts/{openapi,schemas}.ts` | **generated** | `make contracts-gen` | — |
| `contracts/generated/python/{openapi_models,schemas}.py` | **generated** | `make contracts-gen` | — |
| `contracts/generated/rust/schemas.rs` | **generated** | `make contracts-gen` | — |
| `apps/cowork/src/cards.ts` | code | `RUN_PHASES` ⊕ 1 + lý do | 245/500 |
| `apps/cowork/src/runStatus.ts` | code | `PARKED_PHASES` (tập) · `isWaitingForPerson` · `parkedNotice` · `phaseLabel` | 79/500 |
| `apps/cowork/src/ui/CardView.tsx` | code | `PHASE_TONE` ⊕ 1 · `PhaseIcon` dùng tập | 141/300 |
| `apps/cowork/src/ui/useCoworkChat.ts` | code | copy park theo phase | 203/500 |
| `apps/cowork/src-tauri/src/contracts.rs` | code (test) | `#[cfg(test)] mod tests` — 3 test pin `ChatCardPhase` ↔ file hợp đồng. *(File này **untracked** trên nhánh ⇒ `git diff` không hiện; dùng `git status` để thấy)* | 106/500 |
| `services/ui-v2/src/lib/labels.ts` | code | phủ đủ vốn từ + 2 tập + `isWaitingRunStatus` | 65/500 |
| `services/ui-v2/src/lib/types.ts` | code | union `RunStatus` nêu đúng vốn từ v3 | 395/500 |
| `services/ui-v2/src/pages/Runs.tsx` | code | tab dùng tập dùng chung + nhãn "Đang chờ" | 197/300 |
| `apps/cowork/src/runStatus.test.ts` | **test mới** | 11 test | 114/800 |
| `apps/cowork/src/ui/views.test.tsx` | test | +1 (render thẻ đỗ) | 90/800 |
| `services/ui-v2/src/lib/labels.test.ts` | **test mới** | 6 test | 82/800 |
| `services/ui-v2/src/pages/Runs.test.tsx` | **test mới** | 4 test | 100/800 |
| `services/tests/test_run_status_contract.py` | **test mới** | 11 test | 148/800 |

**KHÔNG chạm:** `docs/specs/**` · `docs/techdebt/TECHDEBT.md` · backend runtime (`_status_vocab.py`, `chat_card_schema.py`, `chat_cards.py`, `chat_stream.py` — đã đúng) · `services/bff/src/**` · `apps/cowork-extension/**` · bất kỳ file ngoài bảng trên (§7).

---

## 3. Lệnh codegen đã chạy (không sửa tay file generated nào)

```bash
# 1. nửa chat-card: re-dump từ CHỦ Python (không sửa tay JSON)
.venv/bin/python -c "import json; from services.runtime.ai.chat_card_schema import chat_card_schema; \
  print(json.dumps(chat_card_schema(), ensure_ascii=False, indent=2))" > contracts/schemas/chat-card.schema.json

# 2. sinh lại 3 ngôn ngữ
export PATH=$HOME/.cargo/bin:$PATH      # cargo-typify + rustfmt
make contracts-gen
```

Output thật (lần cuối):

```
[contracts/bundle] 6 schema file(s) -> 42 type(s) -> tmp/contracts/agentos-contracts.bundle.json
[contracts/gen] ts  <- openapi -> contracts/generated/ts/openapi.ts
[contracts/gen] ts  <- schemas -> contracts/generated/ts/schemas.ts
[contracts/gen] py  <- openapi -> contracts/generated/python/openapi_models.py
[contracts/gen] py  <- schemas -> contracts/generated/python/schemas.py
[contracts/gen] rs  <- schemas -> contracts/generated/rust/schemas.rs
[contracts/gen] ts  typecheck ok (tsc --noEmit)
[contracts/verify-python] ok — models import and construct
[contracts/gen] py  import ok (pydantic models construct)
[contracts/gen] rs  parse ok (rustfmt --check)
[contracts/gen] done — 3 languages generated from 1 contract set
```

**Delta do bản sửa của tôi sinh ra trong `contracts/generated/`** (so với snapshot trước khi sửa — `diff` thật, không phải mô tả):

```
ts/openapi.ts       RunStatus: … | "awaiting_login" | …            (+ docstring)
ts/schemas.ts       phase: … | "awaiting_login" | …
python/openapi_models.py   awaiting_login = 'awaiting_login'       (+ docstring)
python/schemas.py          awaiting_login = 'awaiting_login'
rust/schemas.rs     #[serde(rename = "awaiting_login")] AwaitingLogin,
                    Self::AwaitingLogin => f.write_str("awaiting_login"),
                    "awaiting_login" => Ok(Self::AwaitingLogin),
```

**`#[serde(other)]` / biến thể `Unknown`: KHÔNG thêm** — `cargo typify` không sinh fallback cho enum đóng, và §yêu cầu nói rõ chỉ làm **nếu generator hỗ trợ** (cấm viết tay vào file generated). Union chat-card **cố ý đóng** (`"Closed union: an unknown card is skipped by the client"`), nên hành vi hiện tại (fail loud ở biên) là đúng chủ đích; đã pin bằng test `a_phase_outside_the_contract_is_refused`.

### `make contracts-check` — vì sao KHÔNG thể xanh trong worktree này (đã kiểm, không đoán)

`check.sh` = `gen.sh` **rồi** `git diff --exit-code contracts/generated` → **so với HEAD**, nên nó đỏ với *mọi* thay đổi hợp đồng chưa commit, kể cả thay đổi không phải của tôi. Bằng chứng:

* **Đỏ sẵn TRƯỚC khi tôi sửa gì**: lần chạy đầu tiên (baseline) đã `EXIT=2`, với hunk `services/runtime/edge/policy_pack.py` → `services/runtime/devices/policy_pack.py` trong `ts/schemas.ts`/`python/schemas.py`/`rust/schemas.rs` — đến từ `contracts/schemas/policy-pack.schema.json` **đã sửa (chưa commit) bởi lát trước**, tôi không chạm file đó.
* Giao kèo cấm commit ⇒ không thể làm `git diff` rỗng.

Thay vào đó đã chứng minh **đúng phần substance** của cổng ("generated ≡ f(sources)"): chạy `make contracts-gen` **hai lần**, `cmp -s` cả 5 file generated ⇒ **byte-identical**:

```
IN SYNC  contracts/generated/ts/openapi.ts
IN SYNC  contracts/generated/ts/schemas.ts
IN SYNC  contracts/generated/python/openapi_models.py
IN SYNC  contracts/generated/python/schemas.py
IN SYNC  contracts/generated/rust/schemas.rs
```

⇒ Khi lát sau commit, `make contracts-check` sẽ xanh **nếu** cả hợp đồng lẫn `contracts/generated/` vào cùng một commit (đúng luật trong `contracts/README.md`).

---

## 4. Test mới (28)

### 4.1 `services/tests/test_run_status_contract.py` (mới, 11 test) — cổng hợp đồng ↔ backend

Mọi assertion **suy ra từ vốn từ**, không chép danh sách ⇒ giá trị thứ 9 thêm vào `runs.status` sẽ đỏ ở mọi nơi nó chưa đi tới.

| Test | Ép điều gì |
|---|---|
| `test_the_vocabulary_is_not_empty_and_includes_the_byot_park_state` | chống "cổng quét rỗng luôn xanh"; pin O-5 |
| `TestPublishedContract::test_openapi_run_status_enum_is_the_check_constraint_vocabulary` | `agentos-core.yaml` `RunStatus` **==** `_status_vocab.values("runs","status")` |
| `…::test_the_published_chat_card_schema_is_the_python_owners_output` | `chat-card.schema.json` **== cả tài liệu** `chat_card_schema()` ⇒ dump cũ của **bất kỳ** thẻ nào cũng đỏ (đúng cơ chế đã làm mất `awaiting_login`) |
| `…::test_the_published_run_status_card_admits_every_phase` | phase hợp đồng == `RUN_PHASES` == vốn từ DB |
| `TestGeneratedClients` (4) | python `RunStatus`/`Phase`; TS `openapi.ts`+`schemas.ts` chứa mọi giá trị; Rust có `serde(rename)` **và** nhánh `FromStr` cho mọi phase |
| `TestParkedIsNotTerminal` (3) | `PARKED_RUN_PHASES` ⊂ vốn từ, **∩ TERMINAL = ∅**, `awaiting_login` ∈ PARKED (AD-4), mọi phase có copy VI trong `_PHASE_TEXT` |

### 4.2 Cowork

* `apps/cowork/src/runStatus.test.ts` (**mới**, 11): `RUN_PHASES` **≡** union của client generated bằng **cổng biên dịch** (`Equals<RunPhase, ContractRunPhase>` qua `import type … contracts/generated/ts/schemas`) ⇒ đỏ ở `npm run typecheck`, không chỉ ở vitest. Thêm: `isChatCard` nhận mọi phase / từ chối phase lạ; mọi phase có nhãn ≠ chuỗi máy; park ∩ terminal = ∅; copy park khác nhau theo phase.
  *(Đã thử 2 cách khác và loại: `node:fs` — `tsconfig.json` **cố ý** chỉ khai `types: ["vite/client"]` nên webview không được thấy Node; `?raw` — Vite `Denied ID` vì file ngoài workspace root `apps/cowork`. Cổng type là cách không cần nới config nào.)*
* `apps/cowork/src/ui/views.test.tsx` (+1): render `RunStatusView` với `phase:"awaiting_login"` ⇒ `data-phase` đúng + nhãn "Chờ anh chị đăng nhập" (nửa người-dùng-thấy của O-5).
* `apps/cowork/src-tauri/src/contracts.rs` (**mới 3 test Rust**): đọc `contracts/schemas/chat-card.schema.json` qua `CARGO_MANIFEST_DIR` (khuôn `tests/ipc_surface.rs`), deserialize **mọi** phase trong hợp đồng + round-trip `to_string`; pin riêng `awaiting_login` → `ChatCardPhase::AwaitingLogin`; và phase ngoài hợp đồng **bị từ chối** (ghi lại chủ đích "enum đóng, không `serde(other)`").

### 4.3 Portal

* `services/ui-v2/src/lib/labels.test.ts` (**mới**, 6): đọc `contracts/generated/ts/openapi.ts`, lấy union `RunStatus`, ép **mọi** giá trị có nhãn VI (fallback trả về chính `status` ⇒ coi là thiếu); `awaiting_login` → "Chờ đăng nhập" + token `status-warn`; tập park/waiting đúng; trạng thái đã kết thúc không phải "đang chờ".
* `services/ui-v2/src/pages/Runs.test.tsx` (**mới**, 4): nhãn tab là "Đang chờ"; **ca làm `awaiting_login` nằm trong tab, ca `succeeded` thì không**; Badge không lọt chuỗi máy; tab "Lỗi" không bị kéo theo.

---

## 5. Đỏ-khi-gỡ — 7/7 thực nghiệm, output THẬT

Mỗi lần: gỡ bản sửa → chạy cổng → phục hồi từ snapshot → `cmp -s` xác nhận **byte-identical**.

| # | Gỡ gì | Cổng | Output thật |
|---|---|---|---|
| **E1** | `RunStatus` enum trong `agentos-core.yaml` bỏ `awaiting_login` | pytest | `FAILED …::test_openapi_run_status_enum_is_the_check_constraint_vocabulary` · `1 failed, 10 passed` |
| **E2** | xoá 1 dòng trong `chat-card.schema.json` (dump cũ) | pytest | `FAILED …::test_the_published_chat_card_schema_is_the_python_owners_output` + `…::test_the_published_run_status_card_admits_every_phase` · `2 failed, 9 passed` |
| **E3** | "sửa hợp đồng nhưng **không** chạy codegen" (strip biến thể khỏi 5 file generated) | pytest · cargo · tsc | pytest `4 failed, 7 passed` (cả 4 test `TestGeneratedClients`) · Rust **`error[E0599]: no variant … named AwaitingLogin … could not compile`** · cowork `tsc`: `src/runStatus.test.ts(45,11): error TS2322: Type 'true' is not assignable to type 'false'` |
| **E4** | `cards.ts` `RUN_PHASES` bỏ `awaiting_login` | tsc · vitest | `TS2322` (cổng type) + 4 × `TS2345` · vitest `× RUN_PHASES is exactly the contract's phase union`, `× parked and terminal never overlap…` |
| **E5** | `isWaitingForPerson` về `=== "awaiting_approval"` + `parkedNotice` về 1 câu | vitest | `× awaiting_login is parked…` (`expected false to be true`) · `× a missing login asks THEM to sign in` (`expected 'Đã gửi cho quản lý duyệt…' to match /đăng nhập/i`) · `× the two park states do not share one sentence` · `3 failed, 8 passed` |
| **E6** | `labels.ts` bỏ nhãn + thu nhỏ tập park | vitest | `× …đều có nhãn tiếng Việt` (`expected [ 'awaiting_login' ] to deeply equal []`) · `× awaiting_login có nhãn riêng` · `× …nằm trong vốn từ hợp đồng` · **kéo theo** `× ca làm đỗ chờ đăng nhập nằm trong tab` + `× Badge hiện nhãn tiếng Việt` · `5 failed` |
| **E7** | `Runs.tsx`: (a) cả filter + nhãn tab; (b) **chỉ** filter | vitest | (a) `2 failed` — `Unable to find an accessible element with the role "button" and name "Đang chờ"` · (b) `1 failed` — `Unable to find an element with the text: Xin nghỉ phép` (ca làm đỗ bị lọc mất khỏi tab) |

Phục hồi: `OK yaml/json byte-identical`, `OK cards.ts`, `OK runStatus.ts`, `OK labels.ts`, `OK Runs.tsx`, 5/5 generated `OK byte-identical`, `RESTORED byte-identical` (rust).

---

## 6. Kết quả cổng (output thật, lần cuối)

```
# codegen
make contracts-gen            → done — 3 languages generated from 1 contract set
                                (chạy 2 lần, cmp 5/5 file: IN SYNC)
make contracts-check          → EXIT=2  (git-diff-vs-HEAD; đỏ SẴN trước khi tôi sửa — §3)

# portal
services/ui-v2 $ npm run check:fe   → CLEAN (lint + check:ts + check:e2e)
services/ui-v2 $ npx vitest run     → Test Files 6 failed | 47 passed (53)
                                      Tests  33 failed | 456 passed (489)
   ⇒ 33 đỏ = ĐÚNG baseline đã nêu, trong ĐÚNG 6 file có sẵn:
     Step5Activated.flow(2) · apiAuth(1) · authToken(10) · Login(11) · TeamCreate.routing(7) · WorkflowRun.upload(2)
   ⇒ passed 446 → 456 (+10 = test mới của tôi); KHÔNG tăng đỏ

# cowork webview
apps/cowork $ npx vitest run        → Test Files 9 passed (9) · Tests 83 passed (83)   [71 → 83, +12]
apps/cowork $ npm run typecheck     → CLEAN

# rust
apps/cowork/src-tauri $ cargo fmt --check            → CLEAN
apps/cowork/src-tauri $ cargo clippy --all-targets -- -D warnings → Finished (0 warning)
apps/cowork/src-tauri $ cargo test                   → 251 passed, 0 failed   [248 → 251, +3]
   cargo test --lib contracts → 3 passed:
     contracts::tests::every_phase_in_the_contract_deserialises ... ok
     contracts::tests::a_parked_shift_waiting_for_a_login_is_one_of_them ... ok
     contracts::tests::a_phase_outside_the_contract_is_refused ... ok
services/edge-gateway $ cargo fmt --check · clippy -D warnings · cargo test → CLEAN · 0 warning · 72 passed

# bff (re-export type TS sinh ra)
services/bff $ npm run check        → 8 files, 114 passed

# backend
test_run_status_contract        11 passed in 5.74s      ← mới
test_chat_cards_schema          34 passed in 12.90s
test_chat_stream_frames         20 passed in 9.16s
test_de_gateway_contract        30 passed, 1 warning    ← tiêu thụ contracts/generated/python
test_migration_pg_integration    8 passed

# code-health / bảo mật
bash scripts/lint-guardrails.sh      → PASSED WITH WARNINGS: 61 warning(s)   (0 BLOCKED)
.venv/bin/python -m ruff check …     → All checks passed!
bash scripts/secret-scan.sh <20 file>→ BLOCK=0  WARN=0  INFO=0   CLEAN
```

LOC: mọi file trong budget (`.tsx` ≤300: Runs 197 · CardView 141 · khác ≤500: types.ts 395 · cards.ts 245 · test ≤800: 148 lớn nhất).

---

## 7. Drift check §13.4

```
$ find . -newer <snapshot lúc bắt đầu> -type f (trừ .git/node_modules/target/tmp/caches)
→ ĐÚNG 20 file, khớp hoàn toàn bảng §2. Không thêm file nào.
```

`tmp/contracts/agentos-contracts.bundle.json` (trung gian của bundler) đã verify **được gitignore** (`.gitignore:42 tmp/`). Không có cờ / tham số / endpoint / trang / tab nào thêm ngoài phạm vi F3.

### Quyết định tự chọn (ghi lại để B soi)

1. **Copy VI theo bề mặt.** Cowork (bề mặt persona, dùng "em"/"anh chị") → `"Chờ anh chị đăng nhập"` + câu notice *"Ca làm đang chờ anh chị đăng nhập hệ thống liên quan. Đăng nhập xong em chạy tiếp ạ."* — khớp `_PHASE_TEXT` của backend và tránh "bạn" (§4.7 coi `bạn`/`tôi` là hard tone issue). Portal (nhãn ngắn, **không** đại từ: "Đang chạy"/"Hoàn thành"/"Lỗi") → `"Chờ đăng nhập"`. Prompt gợi ý "Chờ bạn đăng nhập" — đổi để không vi phạm §4.7 và giữ đúng khuôn nhãn của từng bề mặt.
2. **Đổi nhãn tab `pending`: "Chờ duyệt" → "Đang chờ".** Tab nay chứa 2 lý do chờ; giữ "Chờ duyệt" là copy sai. (Đúng tên mà prompt gọi tab này.)
3. **`labels.ts` phủ ĐỦ vốn từ**, tức thêm cả `pending`/`awaiting_approval`/`degraded` chứ không chỉ `awaiting_login`. Lý do: vá đúng một giá trị là per-case (§0 invariant 3) và sẽ không có cổng nào ép được "map ≡ vốn từ"; sửa ở tầng generic mới dựng được `labels.test.ts`. 3 dòng, 0 đổi hành vi cho giá trị cũ.
4. **`parkedNotice` là hàm ở `runStatus.ts`** (chủ của copy phase) thay vì `if` trong `useCoworkChat` — một chủ cho cả tập park và cả hai câu.
5. **KHÔNG nới regex e2e `golden2.spec.ts:188`** (§1.2) và **KHÔNG** thêm `#[serde(other)]` vào file generated (§3).
6. **Không siết `types.ts::RunStatus`** (bỏ `| string`): sẽ là đổi hợp đồng type cho mọi consumer Portal, ngoài phạm vi F3 — thay vào đó ghi chú trong file + cổng runtime ở `labels.test.ts`.

---

## 8. Việc còn lại

### 8.1 Cần commit cùng nhau (lát sau / orchestrator)

`contracts/openapi/agentos-core.yaml` + `contracts/schemas/chat-card.schema.json` + **cả 5** file `contracts/generated/**` phải vào **CÙNG một commit** (`contracts/README.md`: *"Both halves of a boundary move at once or not at all"*), rồi `make contracts-check` mới xanh. Tôi không commit theo giao kèo.

### 8.2 Ledger đề nghị (tôi KHÔNG sửa `docs/techdebt/TECHDEBT.md` — ID để orchestrator cấp)

| Ngày | Sev | Area | Nguồn | Mô tả | Fix đề xuất | Status |
|---|---|---|---|---|---|---|
| 2026-10-18 | **P2** | contracts | F3 §3 | `contracts/schemas/chat-card.schema.json` là **dump** của `ai/chat_card_schema.py` nhưng **không có lệnh/cổng nào** sinh lại nó: `gen.sh` chỉ đọc file JSON, nên "sửa Python mà quên dump" đi qua `contracts-check` im lặng — chính cách `awaiting_login` biến mất. Nay đã có test Python so **cả tài liệu**, nhưng việc tạo file vẫn là lệnh gõ tay trong một handoff. | Thêm bước dump vào `scripts/contracts/gen.sh` (hoặc một `scripts/contracts/dump-chat-card.py` được `gen.sh` gọi) để chủ Python → JSON là **codegen**, không phải thao tác tay. | Open |
| 2026-10-18 | P3 | ui-v2 | F3 §7.6 | `services/ui-v2/src/lib/types.ts::RunStatus` kết thúc bằng `\| string` ⇒ union **không** có tác dụng kiểm tra; mọi chuỗi đều hợp lệ nên Portal không thể có cổng biên dịch cho vốn từ trạng thái (Cowork thì có). | Siết union (bỏ `\| string`, thêm nhánh `legacy` tường minh nếu cần) rồi sửa consumer trong cùng một thay đổi; hoặc dùng type từ `contracts/generated/ts/openapi.ts`. | Open |
| 2026-10-18 | P3 | contracts (đỏ sẵn, KHÔNG phải của tôi) | F3 §3 | `contracts/schemas/policy-pack.schema.json` đã sửa (`services/runtime/edge/` → `devices/`) nhưng `contracts/generated/**` **committed** vẫn mang đường dẫn cũ ⇒ `make contracts-check` đỏ với HEAD. Đã chứng minh đỏ **trước** bản sửa của tôi. | Commit `contracts/generated/**` đã regen (bản regen hiện tại trong worktree đã đúng) cùng lát device. | Open |

### 8.3 Chưa làm (ngoài phạm vi, nêu để không ai tưởng đã xong)

* **E2E thật qua kind** cho nửa UI của O-5 (Playwright `--project=cowork` / `e2e:kb`) — giao kèo cấm chạm cụm kind, nên bằng chứng ở đây là **unit + contract + type-gate**, không phải E2E. Trace E2E backend đã có ở `v3-e2e-api-done.md` o5b…o5g (7/7 PASS qua ingress).
* `apps/cowork/e2e/golden2.spec.ts` chưa có lane cho luồng "ca làm đỗ vì thiếu phiên → đăng nhập → chạy tiếp" (chỉ cố ý không nới assertion cũ). Nếu B muốn, đó là một lát e2e riêng.
