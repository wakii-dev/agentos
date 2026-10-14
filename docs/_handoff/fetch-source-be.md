# Fetch-source config — Backend → FE handoff (Stage 1 → Stage 2)

> Backend for the teams/new per-source fetch configuration. The FE (Stage 2) consumes
> these EXACT contracts. SDD: `docs/design/fetch-source-config.html`.
> All routes are under the existing `/v1/teams` router; same auth (Bearer JWT) + tenant
> as the sibling spec routes (`GET …/spec`, `PATCH …/fetch-source`).

---

## (a) GET capabilities endpoint — the LIVE dropdown registry

```
GET /v1/teams/fetch/live-capabilities
Authorization: Bearer <jwt>            # 401/403 without it
```

> Path is **2-segment** (`fetch/live-capabilities`) on purpose — it cannot collide with
> `GET /v1/teams/{session_id}`. No session_id needed (the registry is global).

**Response** `200`:

```jsonc
{
  "ok": true,
  "data": {
    "capabilities": [
      {
        "id": "fetch_competitor_prices",          // == access_method (use as the dropdown value)
        "access_method": "fetch_competitor_prices",
        "label": "Dò giá đối thủ (trang công khai)",
        "description": "Thu thập giá đối thủ ...",
        "needs_session": false,                    // true ⇒ FE must prompt to bind a login session
        "session_role": null,                      // e.g. "fetch.cqt" when needs_session
        "params": [
          {
            "name": "targets",
            "type": "array",                       // string | number | date | boolean | array
            "label": "SKU cần dò giá (để trống = dùng mục tiêu lúc chạy)",
            "required": false,
            "placeholder": "",
            "item_fields": [                        // present ONLY for type=="array" — render a repeatable sub-form
              {"name": "sku", "type": "string", "label": "Mã SKU của ta", "required": true, "placeholder": "VD: SP123456"},
              {"name": "url", "type": "string", "label": "URL trang đối thủ", "required": true, "placeholder": "https://tiki.vn/..."},
              {"name": "competitor", "type": "string", "label": "Tên đối thủ", "required": false, "placeholder": "VD: tiki"}
            ]
          }
        ]
      }
      // ... fetch_cqt_sources, fetch_bi_source, fetch_einvoice_sources (needs_session=true)
    ]
  }
}
```

- Each capability object has EXACTLY these keys: `id`, `access_method`, `label`,
  `description`, `params`, `needs_session`, `session_role`. **No internal wiring**
  (`generic_resolvable`/`dedicated_resolver`/`activity`) is exposed.
- Each param: `{name, type, label, required, placeholder}` + optional `item_fields`
  (only when `type=="array"`).

---

## (b) setFetchSource body shape — per source

```
PATCH /v1/teams/{session_id}/agents/{agent_id}/operations/{op_id}/fetch-source
Body: { "source": <one of recording|live|upload|api>, "config": <object|null> }
```

`config` is optional; when present it is folded into the SAME validated edit
(no separate call). Per source:

| source | `config` shape |
|---|---|
| `api` | **unchanged** — `{ url, method, query, headers, body, response_format, record_path, timeout_seconds, auth }` (non-secret only). |
| `live` | `{ "access_method": "<id from GET>", "params": { ...declared params... } }` |
| `recording` | `{ "recording_id"?: str, "dynamic_params"?: {<key>: <str>}, "session_phase_end"?: int>=0 }` |
| `upload` | `{ "name"?: str (non-empty), "expected"?: string[] }` |

Example — live (price):
```json
{ "source": "live",
  "config": { "access_method": "fetch_competitor_prices",
              "params": { "targets": [ { "sku": "S1", "url": "https://tiki.vn/s1", "competitor": "tiki" } ] } } }
```

**Responses:**
- `200` → `{ "ok": true, "data": { "spec": <full agent spec>, "version": <int> } }`
- `422` `{ "detail": { "error": "INVALID_FETCH_CONFIG", "detail": "<msg>" } }` — bad live
  access_method / bad params / bad recording / bad upload config (fail-loud).
- `422` `{ "detail": { "error": "INVALID_SOURCE", ... } }` — `source` not in the enum.
- `404` `{ "detail": { "error": "FETCH_OP_NOT_FOUND", ... } }` — op id missing.
- `401/403` — no/invalid auth.

> Switching source is **clean**: api keys are cleared when you switch to live/upload, etc.
> The persisted trial verdict is invalidated on every edit (existing R-11/R-13 behaviour).

The fetch-SECRET route is unchanged and still **api-only**:
```
POST /v1/teams/{session_id}/agents/{agent_id}/operations/{op_id}/fetch-secret
Body: { "kind": "token|basic_password|client_secret|login_password", "secret": "<raw>" }
→ 200 { "ok": true, "data": { "secret_ref": "<vault key>" } }   # secret VALUE never echoed
→ 422 { "error": "NOT_API_OP" }                                  # op missing or not source=api
```

---

## (c) Canonical params shape per source AFTER apply (what `data.spec` carries)

The op's `params` after a successful PATCH (read back from `data.spec.operations[i].params`):

```jsonc
// api       (unchanged)
{ "source": "api", "url": "...", "method": "GET", "auth": { "type": "...", "secret_ref": "..." }, ... }

// live      (capability chosen)
{ "source": "live", "access_method": "fetch_competitor_prices",
  "params": { "targets": [ { "sku": "S1", "url": "https://tiki.vn/s1", "competitor": "tiki" } ] } }
// live      (switched to live, not yet configured) → bare, FE shows "chọn năng lực"
{ "source": "live" }

// recording
{ "source": "recording", "access_method": "browser_recording", "recording_id": "rec_...",
  "dynamic_params": { "from_Date": "2026-01-01" }, "session_phase_end": 2 }

// upload
{ "source": "upload", "name": "cqt", "expected": ["col_a", "col_b"] }
```

- `live.params` carries ONLY the capability's declared param names (unknown keys are
  dropped server-side). An unknown `access_method` is dropped → a bare `{source:"live"}`.
- Source-agnostic keys (`format`, `sheet`, `columns`, `date_field`) are preserved across
  a source switch.

---

## (d) Registered capabilities + needs_session

| access_method (`id`) | label | needs_session | session_role | resolvable now? |
|---|---|---|---|---|
| `fetch_competitor_prices` | Dò giá đối thủ (trang công khai) | **false** | — | ✅ via dedicated price resolver |
| `fetch_cqt_sources` | Cổng CQT — HDDT/MTT | **true** | `fetch.cqt` | ⏳ follow-up (file-based output) |
| `fetch_bi_source` | Báo cáo BI nội bộ (FAF001) | **true** | `fetch.bi` | ⏳ follow-up |
| `fetch_einvoice_sources` | Cổng hoá đơn điện tử — tra cứu MTT | **true** | `fetch.einvoice` | ⏳ follow-up |

> FE: when `needs_session=true`, surface the existing “bind a login session” affordance
> (the run-start session binding) — the run will fail-closed without it. The tax
> capabilities are pickable now; their live run-path resolver is a backend follow-up
> (see SDD “tax-capability feasibility verdict”), so a tax live op fail-closes
> (`FetchNotAvailable`) at run time until wired — the FE can still let users select +
> configure them.

---

## (e) Field name/case the FE MUST mirror

- **`access_method`** (snake_case) — the chosen capability id; this is the `id` returned
  by the GET endpoint. Send it under `config.access_method`.
- **`params`** (snake_case) — the live capability args object; keys are the param `name`s
  from the GET endpoint (e.g. `targets`, and inside each target: `sku`, `url`,
  `competitor`).
- **`needs_session`**, **`session_role`** (snake_case) — read-only flags from the GET.
- Recording: **`recording_id`**, **`dynamic_params`**, **`session_phase_end`** (snake_case).
- Upload: **`name`**, **`expected`** (snake_case).
- Error envelope: backend returns FastAPI `{ "detail": { "error": "...", "detail": "..." } }`
  — read `detail.error` for the machine code (`INVALID_FETCH_CONFIG` / `INVALID_SOURCE` /
  `FETCH_OP_NOT_FOUND` / `INVALID_SPEC`).

All request/response keys are **snake_case** (consistent with the sibling spec routes).
Add the GET method to the typed `lib/api` layer (no raw `fetch`), per `frontend.md`.
