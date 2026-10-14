---
inclusion: fileMatch
fileMatchPattern: 'services/ui/**'
---

# Frontend Rules (frt-aix-bo)

> **↑ Application của north-star `harness-first.md`** (Harness / AI Agent OS) — FE là surface điều khiển/quan sát của **Governance + Orchestration**; token/router/typed-api giữ surface đó nhất quán. Áp rule dưới trong khung harness.

> **Hard rule** — Loaded mỗi session. Canonical đầy đủ ở `docs/conventions/frontend-architecture.md §14`; file này import **rule P0–P1 critical** + framing.
> Vi phạm P0/P1 = **BLOCK** trước commit (diff-scoped `eslint --quiet` trong pre-commit gate).
>
> **Ngăn lỗi:** raw palette phá theming/dark-mode; `window.location.href` reload cả SPA; raw `fetch` lệch khỏi typed api layer; thiếu a11y.

## 1. Invariant

- Mọi style qua **semantic token**; mọi nav intra-app qua **router**; mọi data qua **typed `lib/api.js` + TanStack Query**; mọi control có **a11y label + focus management**.

## 2. Anti-pattern CẤM (BLOCK)

| Anti-pattern | Severity | Fix |
|---|---|---|
| Raw Tailwind palette (`bg-green-500`, `text-blue-700`, `border-gray-200`, `ring/from/to/via-{color}-{n}`) | **P0** | Semantic token (`bg-status-ok-bg`, `text-ink`, `border-line-soft`) |
| `window.location.href` cho nav intra-app | **P0** | `useNavigate()` (react-router-dom); SSO external redirect OK kèm comment + flag |
| Raw `fetch()` trong page/component | **P1** | Thêm method vào `lib/api.js`, gọi qua TanStack Query |
| `(api as any).method()` | **P1** | Thêm typed signature vào `lib/api.js` trước |
| Thiếu `htmlFor` / `aria-label` | **P1** | Pair `<label htmlFor>` với `<input id>`; icon-only button cần `aria-label` |
| Modal/drawer không focus trap | **P1** | Tab/Shift+Tab phải cycle trong overlay |

## 3. Conformance gate

- Trước commit: diff-scoped `eslint --quiet` (pre-commit gate) **pass**; palette **net-zero**; i18n `en` == `vi` **balanced**.

## 4. Canonical references

- Full rules (token table, theming, routing, data-fetch, state, i18n, hierarchy, naming, a11y, testing, prototype contract, P2 anti-patterns, ADR deviation process): **`docs/conventions/frontend-architecture.md`**.
- Op-chain edit surface (1 shared core): xem `teams-wizard-architecture.md` (INV-2).

## 5. Khi nghi ngờ — hỏi, đừng đoán

Deviation cần **ADR** (xem canonical doc). Không tự ý raw-palette / raw-fetch "tạm thời".
