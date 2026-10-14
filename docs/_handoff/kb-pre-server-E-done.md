# kb-pre-server — Stage 1, agent E (transcript) — done

> Branch `feat/khoipd-kb-policy-chatbot` · 2026-10-13 · **không commit, không deploy** (theo đề bài; E2E qua ingress thuộc stage sau).
> Ba việc trong một lát: **TD-0343** transcript mở ở tin mới nhất + "Xem tin cũ hơn" · **TD-0346** `?offset=`/`?page=` fail-loud · **TD-0347** frame busy khớp kiểu FE.

## 1. Files changed

**Backend**

| File | LOC (budget) | Thay đổi |
|---|---|---|
| `services/api/_kb_chat_contract.py` | **MỚI** 158 (500) | Hợp đồng wire của route KB chat: `DONE_FIELDS` + `DONE_DEFAULTS` + `done_payload`, `own_conversation` (R-09), `forbid_offset_params`, `cursor_errors`, `conversation_detail`. |
| `services/api/routes_kb_chat.py` | 383 (400) | `GET /kb/conversations/{id}` nhận `before`; cả 2 read gọi `forbid_offset_params` + `cursor_errors`; mọi frame `done` đi qua `done_payload`. Chuyển 4 helper sang file trên để về dưới ngưỡng. |
| `services/runtime/ai/kb_conversation_page.py` | 198 (500) | + `message_page()` (keyset `(created_at DESC, id DESC)`, đọc `limit+1`, đảo về thứ tự thời gian); `_COLUMNS` → `_LIST_COLUMNS` + `_MESSAGE_COLUMNS`; docstring: MỘT codec cursor cho CẢ HAI pager. |
| `services/runtime/ai/kb_answer_store.py` | 499 (500) | + `list_message_page()` (cửa API import); `list_messages` uỷ quyền cho `message_page` ⇒ SQL `kb_message` còn MỘT chỗ. |
| `services/api/admission.py` | 457 (500) | Chỉ docstring `busy_event`: bỏ câu "field nào surface không điền thì mặc định `None`" (đã sai) → surface chiếu bằng zero-value của hợp đồng. |

**Frontend (`services/ui-v2`)**

| File | LOC (budget) | Thay đổi |
|---|---|---|
| `src/components/kb/useTranscriptScroll.ts` | **MỚI** 49 (500) | Mở hội thoại ⇒ cuộn xuống đáy; chèn tin cũ ⇒ giữ khoảng cách tới đáy (`useLayoutEffect`, không nhảy). |
| `src/components/kb/useKbChat.ts` | 295 (500) | `detail`: `useQuery` → `useInfiniteQuery` (CÙNG queryKey); + `messages` (ghép trang theo thời gian) + `detailScope`. |
| `src/pages/KbChat.tsx` | 208 (300) | Vùng cuộn transcript + nút "Xem tin cũ hơn" (+ Spinner / ErrorNote / "Thử lại"); lỗi trang cũ KHÔNG hiện như lỗi toàn khung. |
| `src/lib/kbApi.ts` | 170 (500) | `getConversation(id, {before, limit})` + `MESSAGE_PAGE_SIZE = 50`. |
| `src/lib/kbTypes.ts` | 279 (500) | `KbConversationDetail` += `older_cursor`/`has_older`; `KbDone.conversation_id: string \| null`. |
| tests | — | `src/pages/KbChat.test.tsx` 793 (800) +4 test; `src/lib/kbApi.test.ts` +2 assertion. |

**BE tests** — `services/tests/test_kb_transcript_paging.py` **MỚI** 225 (800), 12 test · `test_kb_conversation_paging.py` 200 +3 test · `test_kb_routes.py` 683 +1 test và sửa 1 assertion (xem §5).

## 2. API — before / after

### `GET /kb/conversations/{id}` (TD-0343)

**Before**

```
GET /kb/conversations/{id}?limit=<int, clamp 500>
200 → { id, title, status, scope|null, created_at, updated_at,
        messages: [ KbMessage … ] }        # 50 tin CŨ NHẤT (ORDER BY created_at LIMIT n)
```

Hội thoại >25 lượt mở lại là thấy các lượt ĐẦU; không tham số nào tới được lượt mới nhất.

**After** (`docs/conventions/api-contract.md` §3 — cursor only)

```
GET /kb/conversations/{id}?limit=<default 50, clamp 500>&before=<opaque|absent>
200 → { id, title, status, scope|null, created_at, updated_at,
        messages: [ KbMessage … ],         # MỘT trang, luôn oldest-first TRONG trang
        older_cursor: "<base64url>" | null,# trang ngay TRƯỚC trang này; null ⇔ hết
        has_older: true | false }
400 → { "detail": { "error": "INVALID_CURSOR", "detail": "con trỏ phân trang không hợp lệ" } }
400 → { "detail": { "error": "OFFSET_PAGINATION_UNSUPPORTED",
                    "detail": "không hỗ trợ phân trang theo offset — dùng con trỏ (cursor / before)" } }
404 → { "detail": { "error": "CONVERSATION_NOT_FOUND" } }     # R-09 KHÔNG đổi
```

- Không `before` ⇒ trang MỚI NHẤT. `before=<older_cursor>` ⇒ trang cũ hơn liền kề.
- Envelope **mở rộng thêm 2 key**, không rename/bỏ key nào (test chốt đúng bộ key + bộ key của `KbMessage`).
- Keyset: `AND (m.created_at, m.id) < (%s, %s)` + `ORDER BY m.created_at DESC, m.id DESC LIMIT %s` (đọc `limit+1` để biết còn trang, bỏ dòng dư, đảo lại). **Tie-safe**: hai tin cùng `created_at` tới micro giây không bị lặp/bị bỏ (có test riêng, đỏ khi gỡ `, m.id`).
- Cursor **dùng lại codec sẵn có** `kb_conversation_page.encode/decode_cursor` (base64url JSON `[iso_ts, id]`, không ký) — KHÔNG mở codec thứ hai. An toàn vì cửa sổ nằm trong một hội thoại route đã chứng minh quyền sở hữu; cursor giả mạo chỉ dịch được window của chính mình, và sai thì 400.
- `limit` **clamp** (`kb_answer_store._clamp`, ceiling 500), không 422 — giữ nguyên hợp đồng của mọi list KB.
- SQL tham số hoá; `direction` (`ASC`/`DESC`) là literal do code quyết, không phải input.

### `GET /kb/conversations` (TD-0346)

Chỉ thêm fail-loud, **envelope không đổi**: `{conversations, next_cursor, has_more}`.

```
?offset= | ?page= | ?per_page=  → 400 OFFSET_PAGINATION_UNSUPPORTED   (trước: 200, bị bỏ qua im lặng)
```

**Key `conversations` GIỮ NGUYÊN** (không rename sang `items` như ví dụ api-contract §3): đổi tên là breaking change cho FE + e2e + test đang đọc key này, phải có ADR + cửa sổ deprecation. Đã ghi vào ledger ở §6 và có test chốt bộ key hiện tại.

### SSE `done` — frame busy (TD-0347)

Producer: `admission.busy_event` (generic, chỉ điền `reply/verdict/tier/turn_id`) → surface chiếu qua `done_payload` với **zero-value của hợp đồng**, KHÔNG phải `None`:

| field | before (busy) | after (busy) | KbDone |
|---|---|---|---|
| `citations` / `scope_options` / `clarify_options` | `null` | `[]` | `…[]` (non-null) |
| `contact` | `null` | `""` | `string` (non-null) |
| `intent` / `scope` / `message_id` / `standalone_question` | `null` | `null` | nullable — đúng |
| `conversation_id` | `null` | `null` | **đổi type → `string \| null`** |

Chọn **sửa producer** (đúng tầng: `done_payload` là cửa chiếu DUY NHẤT cho MỌI frame `done`, cả `emit_done`), **cộng một chỗ sửa type**: lượt bị chặn ở cửa admission thật sự KHÔNG có hội thoại nào, nên `conversation_id` nullable là mô tả đúng sự thật — và hook FE đã dựa vào chính chỗ đó (`!done.conversation_id` ⇒ giữ lượt tạm, không điều hướng). `emit_done` (`kb_answer_frames.py`) **không sửa** — nó vốn đã điền đủ zero-value; `DONE_DEFAULTS` chỉ sao lại đúng bộ giá trị đó.

## 3. FE hook shape

```ts
// Context7 /tanstack/query/v5.90.3 · bản cài thực tế: @tanstack/react-query 5.102.8
const detail = useInfiniteQuery({
  queryKey: conversationKey(conversationId ?? ""),            // GIỮ NGUYÊN key
  queryFn: ({ pageParam }) =>
    kbApi.getConversation(conversationId as string, { before: pageParam }),
  initialPageParam: null as string | null,
  getNextPageParam: (lastPage) => lastPage.older_cursor ?? undefined,  // "next" = CŨ HƠN
  enabled: !!conversationId,
});
const messages = [...(detail.data?.pages ?? [])].reverse().flatMap((p) => p.messages);
```

**Vì sao `getNextPageParam` chứ không phải `getPreviousPageParam`** (dù hướng đi là về quá khứ) — đọc source bản ĐANG CÀI, `node_modules/@tanstack/query-core/build/modern/infiniteQueryBehavior.js`:

```js
const param = currentPage === 0 ? oldPageParams[0] ?? options.initialPageParam
                                : getNextPageParam(options, result);
if (currentPage > 0 && param == null) break;
```

Mỗi lần `invalidateQueries` (sau MỖI lượt) query-core nạp lại từ `pageParams[0]` rồi **suy ra tham số trang sau bằng `getNextPageParam` trên dữ liệu vừa nạp**. Hệ quả:

- đặt "cũ hơn" ở hướng `next` ⇒ nạp lại tự xâu đúng: trang mới nhất được làm mới (2 tin vừa thêm có mặt), các cửa sổ cũ TRƯỢT theo ⇒ **không hở khoảng tin ở giữa**, và các trang đã bấm "Xem tin cũ hơn" vẫn còn.
- nếu đặt ở hướng `previous`: lần nạp lại lấy `pageParams[0]` (= trang CŨ NHẤT đã tải) rồi gọi `getNextPageParam` → `undefined` → `break` ⇒ transcript **co lại còn một trang**. Đây là lý do kỹ thuật, không phải sở thích.

Giữ nguyên: stream append (`live`), dọn lượt tạm khi transcript đã có `message_id` (giờ đọc `messages` đã ghép trang), `invalidateQueries` sau mỗi lượt, `activeScope` (phạm vi đọc ở trang mới nhất).

**UI** — vùng cuộn `max-h-[calc(100vh-24rem)] overflow-y-auto` (cùng kiểu với cột lịch sử vừa ship), nút "Xem tin cũ hơn" ở ĐẦU khung: `aria-label`, `disabled` + `Spinner label="Đang tải tin cũ hơn…"` khi nạp; lỗi ⇒ `ErrorNote` + nút `aria-label="Thử tải lại tin cũ hơn"` và **không** xoá phần đã đọc; `has_older=false` ⇒ ẩn nút. Chỉ token semantic (`text-muted`, `border-line`, `border-dashed`, `focus-visible` của `Button`) — không palette thô, không raw `fetch`, không `window.location`.

**Giữ chỗ cuộn khi chèn tin cũ**: `keepPositionForOlder()` ghi `scrollHeight - scrollTop` ngay lúc bấm; `useLayoutEffect` đặt lại `scrollTop = scrollHeight - khoảng_cách` sau khi DOM dài ra ⇒ đoạn đang đọc nằm y chỗ cũ.

## 4. Tests (số thật)

| Lane | Lệnh | Kết quả |
|---|---|---|
| BE mới | `pytest services/tests/test_kb_transcript_paging.py` | **12 passed** |
| BE lát này | `pytest test_kb_transcript_paging test_kb_conversation_paging test_kb_routes test_admission` | **81 passed** |
| BE lane đề bài | `pytest services/tests -k 'kb_routes or conversation or kb_chat or admission or transcript'` | **159 passed, 1 skipped** |
| BE phụ thuộc store | `pytest test_kb_frame_policy test_kb_answer_cascade test_teams_chat_store` | **55 passed** |
| FE | `vitest run src/pages/KbChat.test.tsx` | **33 passed** (4 test mới) |
| FE lane KB | `vitest run src/lib src/components/kb src/pages/KbChat.test.tsx` | 84 passed / **6 failed = đỏ sẵn TD-0336** (`sse.test.ts` 5 + `uploadRunFile.test.ts` 1, đều chết ở `localStorage` của jsdom lane). Bằng chứng không phải do mình: `git status --porcelain` trên `src/lib/sse.ts`, `sse.test.ts`, `uploadRunFile.test.ts` **rỗng** (không ai sửa), và lỗi là thiếu global của môi trường. |
| Typecheck | `npx tsc --noEmit` | OK |
| Lint | `npx eslint --quiet` (7 file FE đã đổi) | OK · `ruff check` (5 file BE) OK |
| Guardrails | `scripts/lint-guardrails.sh` (whole-repo) | 2 BLOCK **y hệt baseline** (`spec_workflow.py`, `intake_from_columns.py`) — không file nào của lát này |
| Secret scan | `scripts/secret-scan.sh` (15 file) | **CLEAN** (BLOCK=0 WARN=0) |

### Red-when-removed (chứng minh test thật sự bắt lỗi)

| Gỡ bỏ gì | Test đỏ |
|---|---|
| cửa sổ mới nhất (`newest=True` → `False`) | 1 failed — `test_opening_a_long_thread_returns_its_newest_page` |
| tie-break `(created_at, id)` → chỉ `created_at` | 1 failed — `test_a_created_at_tie_across_the_page_boundary_…` |
| `forbid_offset_params` + `cursor_errors` | **12 failed** (forged cursor ×2 endpoint, offset/page/per_page ×2 endpoint) |
| `DONE_DEFAULTS` → `.get(k)` trần | 2 failed — `test_busy_frame_fills_every_field_the_fe_type_declares_non_null`, `test_chat_busy_frame_when_admission_rejects` |
| đảo thứ tự TRANG khi ghép (`.reverse()`) | 1 failed — FE "chèn trang cũ LÊN ĐẦU" |
| anchor giữ khoảng cách tới đáy | 1 failed — `expected 1500 to be 900` |
| gate `hasNextPage` của nút | 2 failed — FE "ẩn nút khi hết" + "chỉ có một trang" |

Phục hồi xong: BE 81 passed, FE 33 passed, `tsc` OK.

### Một assertion CŨ đã sửa (không phải nới test)

`test_kb_routes.py::test_chat_busy_frame_when_admission_rejects`: `assert data["citations"] is None` → `== []` (+ `scope_options`/`clarify_options`/`contact`/`conversation_id`). Dòng cũ đang **chốt đúng cái bug TD-0347**; test mới `test_busy_frame_fills_every_field_the_fe_type_declares_non_null` **đọc `KbDone` từ `ui-v2/src/lib/kbTypes.ts`** (parse interface, không chép tay) nên hai phía không lệch nhau âm thầm được nữa.

## 5. Autonomous decisions

1. **File mới tên `_kb_chat_contract.py`** (đề bài gợi ý `_kb_chat_pagination.py` "or similar"): nội dung gồm cả bộ `done`-frame contract — phải chuyển nó ra mới đủ chỗ cho route (`383/400`), và "hợp đồng wire của route KB chat" là cách gọi đúng cho cả 4 helper + `DONE_*`. `DONE_FIELDS` vẫn re-export từ `routes_kb_chat` (`__all__`) nên mọi tham chiếu cũ (`kbTypes.ts`, test) không đổi.
2. **SQL `kb_message` đặt ở `kb_conversation_page`**, `kb_answer_store` giữ cửa (`list_messages`, `list_message_page`) — đúng pattern `list_conversations` đã ship, và `kb_answer_store` đang sát ngưỡng 500 LOC.
3. **`?offset=` chặn ở CẢ HAI read** (không chỉ list như đề bài) — cùng một luật api-contract §3, một helper, một envelope; chặn một nửa thì lại là per-case.
4. **`message_page(newest=False)` báo `has_older=False`** — đọc từ đầu thread thì không có gì cũ hơn dòng đầu, đó là sự thật chứ không phải phỏng đoán; `before=` + `newest=False` ⇒ `ValueError` (lỗi lập trình, fail-loud).
5. **`MESSAGE_PAGE_SIZE = 50`** (= default server), khai một chỗ, test chốt `?limit=50`.
6. **Cuộn theo chữ đang stream**: `liveLength` nằm trong deps của anchor ⇒ khung đi theo câu trả lời đang chạy (lượt do chính người dùng gửi).
7. **Không rename key `conversations` → `items`** (breaking, cần ADR) — ghi ledger, có test chốt key hiện tại.

## 6. TD status lines cho orchestrator (mình KHÔNG sửa `TECHDEBT.md`)

- **TD-0343** → `Done (kb-pre-server-E: GET /kb/conversations/{id} phân trang cursor ?before, trang đầu = tin mới nhất + nút "Xem tin cũ hơn"; test_kb_transcript_paging.py 12 passed, KbChat.test.tsx 33 passed, red-when-removed đủ 4 nhánh)`
- **TD-0346** → `In-progress`: phần fail-loud **Done** (`?offset=/?page=/?per_page=` → 400 `OFFSET_PAGINATION_UNSUPPORTED` trên cả 2 read KB; 6 test). Phần còn **Open**: key envelope vẫn là `conversations`/`messages` chứ không phải `items` của api-contract §3 — rename là breaking change cho FE + e2e, cần ADR + cửa sổ deprecation (đề nghị gộp vào lần sửa api-contract chung, không làm riêng).
- **TD-0347** → `Done (kb-pre-server-E: done_payload chiếu mọi frame done bằng DONE_DEFAULTS ⇒ collection rỗng là [] không phải null; KbDone.conversation_id → string|null vì lượt busy thật sự chưa có hội thoại; test đọc trực tiếp KbDone từ kbTypes.ts, đỏ khi gỡ)`

## 7. Chưa làm / lưu ý cho bước sau

- **E2E qua ingress + deploy: KHÔNG chạy** (đề bài). Việc cần làm ở stage sau: `./scripts/deploy-fast.sh api ui-v2` rồi
  `curl -sk "https://agentops.test/api/kb/conversations/<id>?limit=2"` (xem `older_cursor`/`has_older`), `…&before=<cursor>` (nối đúng, không trùng), `…&before=zzz` → 400, `…?offset=50` → 400; và `npm run e2e:kb` (lane `kb`) cho nút "Xem tin cũ hơn".
- **`src/pages/KbChat.test.tsx` đang 793/800 LOC** — test FE thêm sau PHẢI sang file mới (vd `KbChat.transcript.test.tsx`), đừng nối vào file này.
- **`kb_answer_store.py` 499/500** và **`routes_kb_chat.py` 383/400** — gần ngưỡng, thêm gì nữa thì tách tiếp.
- Transcript của hội thoại dài vẫn nạp **theo yêu cầu** (không virtual scroll): 50 tin/trang, người dùng tự bấm. Nếu cần xem rất sâu thì số trang đã tải tăng và mỗi lần `invalidateQueries` sẽ nạp lại đúng số trang đó (query-core nạp tuần tự) — chưa phải vấn đề ở độ dài hội thoại hiện tại, nhưng đáng theo dõi nếu sau này có thread hàng nghìn tin.
- Nhánh còn **nhiều thay đổi chưa commit của các agent khác** (`knowledge/hybrid.py`, `lexical_support`, `sse_bus_redis.py`, `eval/kb_release_check*`, `heldout.json`…). Khi commit phải `git add` đúng danh sách §1, không `git add .`.
- Trong lúc chạy test giữa stage có một quãng `services/runtime/knowledge/hybrid.py` import `lexical_support` chưa tồn tại (agent D đang ghi) ⇒ 5 test cascade đỏ tạm; sau khi agent D ghi xong, lane 159 passed. Không liên quan tới lát này.
