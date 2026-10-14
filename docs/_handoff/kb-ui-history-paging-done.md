# kb-ui-history-paging — stage done

> Branch `feat/khoipd-kb-policy-chatbot` · 2026-10-13 · **không commit** (theo yêu cầu).
> Hai phần của một lát việc: (A) phân trang cursor cho cột lịch sử hội thoại KB,
> (B) đổi 2 slug tiếng Việt sang tiếng Anh theo rule mới (`.kiro/steering/rules.md` §13.1).

## 1. Files changed

**Backend**

| File | Thay đổi |
|---|---|
| `services/runtime/ai/kb_conversation_page.py` | **MỚI** (127 LOC) — codec cursor mờ + đọc 1 trang keyset `(updated_at DESC, id DESC)`. |
| `services/runtime/ai/kb_answer_store.py` | `list_conversations` trả envelope 1 trang, uỷ quyền cho module trên (vẫn là cửa duy nhất API import). 497 → 495 LOC. |
| `services/api/routes_kb_chat.py` | `GET /kb/conversations` nhận `cursor`; `InvalidCursor` → 400. 382 → 395 LOC (budget 400). |
| `services/tests/test_kb_conversation_paging.py` | **MỚI** (168 LOC) — 10 test. |
| `services/runtime/ai/kb_answer_frames.py` | chỉ comment (slug). |

**Frontend (`services/ui-v2`)**

| File | Thay đổi |
|---|---|
| `src/lib/kbTypes.ts` | + `KbConversationPage`. |
| `src/lib/kbApi.ts` | `listConversations({cursor, limit})` trả envelope; + `CONVERSATION_PAGE_SIZE = 30`. |
| `src/components/kb/useKbChat.ts` | `useQuery` → `useInfiniteQuery` (CÙNG queryKey) + `conversationItems` đã ghép trang. |
| `src/components/kb/ConversationList.tsx` | vùng cuộn giới hạn + "Xem thêm hội thoại" + lỗi/Thử lại. 57 → 109 LOC. |
| `src/pages/KbChat.tsx` | truyền props phân trang + slug mới. 155 → 159 LOC. |
| `src/App.tsx`, `src/lib/nav.ts` | route + nav `to` dùng slug mới. |
| `src/lib/kbApi.test.ts`, `src/pages/KbChat.test.tsx` | cập nhật + 4 test phân trang mới. |
| `e2e/kb.spec.ts`, `e2e/helpers/kb.ts` | **chỉ** đổi slug (8 dòng). |
| `src/components/kb/TimGreeting.tsx` | chỉ comment (slug). |

**Docs** — `docs/guides/admin-portal-guide.html`, `docs/architecture/agentops-system-architecture.html`,
`docs/agentops-platform-architecture.html`, `docs/specs/{kb-policy-chatbot,enterprise-scale-25k,llm-guardrails}.html`
(chỉ chỗ nêu đường dẫn hiện trạng) · `docs/techdebt/TECHDEBT.md` (TD-0268 → In-progress + 2 dòng mới TD-0336/TD-0337).
`docs/_handoff/*` lịch sử: **không sửa**.

## 2. API contract — before / after

**Before**

```
GET /kb/conversations?limit=<int, clamp 500>
200 → { "conversations": [ KbConversationBrief, ... ] }          # không giới hạn trang, không has_more
```

**After** (`docs/conventions/api-contract.md` §3 — cursor only, không `page`/`offset`)

```
GET /kb/conversations?cursor=<opaque>&limit=<default 50, clamp 200>
200 → {
  "conversations": [ KbConversationBrief, ... ],   # GIỮ key cũ ⇒ envelope mở rộng thêm, không phá FE/test cũ
  "next_cursor": "<base64url>" | null,             # null ⇔ hết
  "has_more": true | false
}
400 → { "detail": { "error": "INVALID_CURSOR", "detail": "con trỏ phân trang không hợp lệ" } }
```

`KbConversationBrief` không đổi: `id, title, scope_id, status, created_at, updated_at, scope_label, message_count`.
Owner scoping (R-09) không đổi: `WHERE tenant_id = %s AND user_sub = %s AND status='active'` (tham số hoá);
cursor chỉ **dịch cửa sổ**, không nới điều kiện lọc.

### Cursor format

```
base64url( JSON [ "<updated_at ISO-8601 có micro giây + offset>", "<conversation_id>" ] )   # không padding '='
ví dụ: WyIyMDI2LTEwLTEzVDAyOjI4OjM2LjkwMzY5NCswMDowMCIsImtiY18uLi4iXQ
```

- Keyset: `AND (c.updated_at, c.id) < (%s, %s)` + `ORDER BY c.updated_at DESC, c.id DESC`, đọc `limit + 1`
  để biết còn trang (không `COUNT`), bỏ dòng dư, `next_cursor` lấy từ dòng CUỐI thực trả.
- **Tie-safe**: so sánh theo cặp nên các hội thoại cùng `updated_at` tới micro giây không bị lặp/bị bỏ
  (đây là lỗi mà cursor chỉ-theo-timestamp gây ra; có test riêng).
- ISO-8601 giữ đúng micro giây qua `datetime.fromisoformat` (epoch float sẽ làm tròn → lệch biên trang).
- **KHÔNG ký (HMAC)** — quyết định tự chọn, lý do ghi trong docstring module: cửa sổ nằm trong truy vấn đã
  lọc `tenant_id + user_sub + status`, nên cursor giả mạo chỉ dịch được danh sách của CHÍNH người gọi, không
  vượt biên chủ sở hữu. Cursor sai ⇒ **400 fail-loud**, không âm thầm quay về trang 1.
- Vì sao module mới chứ không dùng helper cursor có sẵn: `reconciliation/cursor.py` ký nhưng payload là vị trí
  ER-2 (`status_rank`/`key_token`/`row_id`) + dùng secret riêng theo domain; `unverified_resolution_service._cursor_encode`
  là private + một field; `guard/event_query` phân trang bằng id thô (api-contract §3 cấm). Không có codec
  `(timestamp, id)` dùng chung. SELECT đặt ở module mới (không nhét vào `kb_answer_store`) vì file đó đang
  sát ngưỡng 500 LOC (§6.2) — `kb_answer_store.list_conversations` vẫn là cửa duy nhất API import.

## 3. FE hook shape

```ts
// Context7 verified: @tanstack/react-query v5.90 (package.json "^5.90.0")
const conversations = useInfiniteQuery({
  queryKey: ["kb", "conversations"],                                   // GIỮ NGUYÊN key
  queryFn: ({ pageParam }) => kbApi.listConversations({ cursor: pageParam }),
  initialPageParam: null as string | null,
  getNextPageParam: (last) => last.next_cursor ?? undefined,           // undefined ⇒ hasNextPage=false
});
const conversationItems = (conversations.data?.pages ?? []).flatMap((p) => p.conversations);
```

- `invalidateQueries({queryKey:["kb","conversations"]})` sau mỗi lượt **vẫn chạy**: react-query nạp lại các
  trang đã tải (trang đầu trước) ⇒ hội thoại vừa trả lời lên đầu, trang đã "Xem thêm" không mất.
  Có test khẳng định lần gọi cuối là `{cursor: null}` (trang 1) và hội thoại mới hiện ra.
- `ConversationList` **không tự gọi API**: nhận `items/hasMore/loadingMore/loadMoreError/onLoadMore`
  (`hasNextPage`, `isFetchingNextPage`, `isFetchNextPageError`, `fetchNextPage` — đều có trong v5).
- Vùng cuộn giới hạn: `max-h-[calc(100vh-22rem)] overflow-y-auto`, chỉ token semantic (`text-muted`,
  `border-line`, `bg-card-2`, `focus-visible:ring-accent`) — không màu palette thô.
- A11y: nút "Xem thêm hội thoại" có `aria-label`, `disabled` + `Spinner label="Đang tải thêm…"` khi đang nạp;
  lỗi ⇒ `ErrorNote` + nút `aria-label="Thử tải lại hội thoại"`; mọi nút giữ `focus-visible`.
- Hội thoại đang mở mà **chưa** nằm trong các trang đã tải thì KHÔNG nạp vét hết: khung chat vẫn mở theo URL
  (query `detail` độc lập) — chỉ cột lịch sử chưa highlight tới khi người dùng bấm "Xem thêm".

## 4. Slug rename (pre go-live — đổi thẳng, KHÔNG alias/redirect)

| Cũ | Mới |
|---|---|
| `/hoi-dap`, `/hoi-dap/:conversationId` | `/kb-chat`, `/kb-chat/:conversationId` |
| `/an-toan-noi-dung` | `/content-safety` |

Nhãn hiển thị **không đổi**: "Hỏi đáp quy định", "An toàn nội dung".

```
$ grep -rn 'hoi-dap\|an-toan-noi-dung' services/ui-v2 services/api services/runtime docs/guides
(none)
```

Toàn repo chỉ còn 2 file **lịch sử** (cố ý không sửa): `docs/techdebt/TECHDEBT.md`, `docs/_handoff/stage-3-done.md`.

## 5. Test counts

| Lane | Lệnh | Kết quả |
|---|---|---|
| BE mới | `pytest services/tests/test_kb_conversation_paging.py` | **10 passed** |
| BE lane KB | `pytest services/tests -k 'kb_routes or conversation or kb_chat'` | **121 passed, 1 skipped** |
| FE lane KB | `vitest run src/lib/kbApi.test.ts src/pages/KbChat.test.tsx` | **32 passed** (4 test phân trang mới) |
| FE toàn bộ | `vitest run` | 104 passed / 17 failed — baseline HEAD sạch: 97 passed / **20 failed** ⇒ 0 fail mới, +7 |
| Typecheck | `npx tsc --noEmit` | OK |
| Lint | `npx eslint --quiet <10 file đã sửa>` | OK |
| Guardrails | `scripts/lint-guardrails.sh` | 2 BLOCK (`spec_workflow.py`, `intake_from_columns.py`) — **y hệt ở HEAD sạch**, không thuộc diff này |
| Secret scan | `scripts/secret-scan.sh <file đã sửa>` | **CLEAN** (BLOCK=0 WARN=0) |
| E2E kind | `playwright test --project=kb` | lượt 1: 12/15 · lượt 2 (3 test đỏ): test 2 pass ⇒ **13/15**; 2 đỏ sẵn → TD-0337 |

**Red-when-removed (chứng minh test thật sự bắt lỗi)**

| Gỡ bỏ gì | Test đỏ |
|---|---|
| tie-breaker `(updated_at, id)` → chỉ `updated_at` | `test_pages_cover_every_conversation_once_including_ties` |
| `InvalidCursor → 400` (đổi thành trả trang rỗng) | 3 case `test_forged_cursor_is_rejected_not_silently_page_one` |
| nút "Xem thêm" (gate `hasMore`) | 2 test phân trang FE |
| ghép trang (`flatMap` → chỉ trang cuối) | test "nối thêm trang 2" |

Khôi phục xong: BE 10 passed, FE 29 passed.

## 6. E2E qua ingress (bằng chứng curl — id đã ẩn)

`./scripts/deploy-fast.sh api ui-v2` → api 2/2 Running, ui-v2 Running.
Token: `POST https://agentops.test/api/auth/login {"username":"finance.lead","password":"demo"}`.

```jsonc
// GET /api/kb/conversations?limit=2
{
  "conversations": [
    { "id": "kbc_<redacted>", "title": "Tôi nghỉ việc trước thời hạn báo trước t", "updated_at": "2026-10-13T02:36:44.137981Z", "message_count": 8 },
    { "id": "kbc_<redacted>", "title": "Nghỉ phép năm được mấy ngày?",             "updated_at": "2026-10-13T02:28:36.903694Z", "message_count": 8 }
  ],
  "next_cursor": "WyIyMDI2LTEwLTEzVDAyOjI4OjM2LjkwMzY5NCswMDowMCIsImtiY188cmVkYWN0ZWQ-Il0",
  "has_more": true
}

// GET /api/kb/conversations?limit=2&cursor=<next_cursor>  → nối tiếp đúng vị trí, không trùng dòng
{
  "conversations": [
    { "id": "kbc_<redacted>", "title": "Nghỉ phép năm được mấy ngày?", "updated_at": "2026-10-13T02:26:20.623920Z" },
    { "id": "kbc_<redacted>", "title": "chào em",                      "updated_at": "2026-10-13T02:23:21.335282Z" }
  ],
  "next_cursor": "WyIyMDI2LTEwLTEzVDAyOjIzOjIxLjMzNTI4MiswMDowMCIsImtiY188cmVkYWN0ZWQ-Il0",
  "has_more": true
}
```

Mốc thời gian trang 2 (02:26:20) **nhỏ hơn** dòng cuối trang 1 (02:28:36) ⇒ keyset tiến đúng, không lặp.

```
cursor giả mạo (`?cursor=khong-phai-cursor`) → status=400
  {"detail":{"error":"INVALID_CURSOR","detail":"con trỏ phân trang không hợp lệ"}}
?limit=9999  → rows: 200  has_more: true          (clamp đúng ngưỡng 200)
?offset=50   → status=200 (tham số bị bỏ qua — không có phân trang offset)
```

Playwright lane `kb` (cluster thật): test 11 "refresh giữ hội thoại theo URL" pass với
`toHaveURL(/\/kb-chat\/kbc_[a-z0-9]+$/)`; test 12 pass với `toHaveURL(/\/content-safety$/)` + bấm nav;
test 7/11 (RBAC) pass ⇒ slug mới chạy thật trên pod, nhãn nav giữ nguyên.

## 7. Autonomous decisions

1. **Cursor không ký** (lý do ở §2) — api-contract chỉ yêu cầu "mờ, không lộ id thô".
2. **Module mới `kb_conversation_page.py`** thay vì nhét vào `kb_answer_store.py` (ngưỡng 500 LOC).
3. **Giữ key `conversations`** trong envelope (thay vì `items` như ví dụ api-contract) ⇒ thay đổi cộng thêm,
   không phá FE/test hiện có; cùng kiểu với `/guard/events` (`events`).
4. **`limit` clamp chứ không 422** — giống mọi list KB khác (`_clamp`); ngưỡng riêng `MAX_PAGE_LIMIT = 200`
   (không hạ `MAX_LIST_LIMIT = 500` của transcript để tránh đổi hành vi ngoài phạm vi).
5. **FE xin `limit=30`** qua `CONVERSATION_PAGE_SIZE` (một chỗ khai, test khẳng định `?limit=30`).
6. Stub `localStorage` trong `kbApi.test.ts` — bắt buộc, nếu không thì assertion đường dẫn của chính việc này
   không bao giờ chạy (lỗi môi trường đỏ sẵn → TD-0336).

## 8. Nợ đã ghi (§10)

- **TD-0268** → `In-progress`: phần `/kb/conversations` **Done** (có bằng chứng); `/kb/documents` + `/kb/unanswered` còn Open.
- **TD-0336** (P2, mới): jsdom lane vitest không cấp `localStorage` ⇒ `sse.test.ts` + `uploadRunFile.test.ts` đỏ sẵn.
- **TD-0337** (P2, mới): 2 scenario e2e `kb` đỏ sẵn (copy từ chối lệch expectation; cổng FAQ publish timeout) + test 2 flaky do backpressure.

## 9. Chưa làm / lưu ý cho bước sau

- Không commit (theo yêu cầu). Nhánh `feat/khoipd-kb-policy-chatbot` còn **nhiều thay đổi chưa commit của
  việc khác** (`kb-dialog-quality`: `kb_persona.py`, `kb_answer*.py`, `faq_*`, `eval/*`…) — khi commit phải
  `git add` đúng danh sách ở §1, đừng gom cả cây.
- `/kb/documents` + `/kb/unanswered` vẫn chưa phân trang (TD-0268 phần còn lại) — màn quản trị KB giữ nguyên.
