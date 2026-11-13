# AgentOS v3 — Handoff (2026-10-19)

> Owner: KhoiPD@fpt.com · Repo `frt-public-projects/aix-bo/agentos` · Nhánh tích hợp `ci`
> Đọc file này trước. Chi tiết nằm ở các link; không chép lại nội dung.

## 1. Trạng thái một đoạn

AgentOS v3 đã merge vào `ci` qua **MR !1** (`1a17d4b`). Gồm: Dạy việc bằng chat (Portal), phân quyền
người ↔ nhân viên số, duyệt theo người được giao, BYOT, danh tính dịch vụ có cấp phép, bước chạy trên
máy người dùng (server + Edge Gateway + Cowork), API đổi tên `/teams` → `/teach`. Ba spec
(`v3-teach-byot`, `v3-device-execution`, `v3-stage3-unblock`) đều đạt cột Chứng minh qua ingress kind
**trừ** chặng chạy trên máy thật (Chrome thật ↔ app Cowork) — đang chờ nạp extension để kiểm tay.

**Responsible AI Checklist chưa làm** — bắt buộc trước mọi deploy ra ngoài kind local (ADR-0071).

## 2. MR đang mở

| MR | Nội dung | Việc cần làm |
|---|---|---|
| !2 | cập nhật tracker sau MR !1 | review + merge |
| !3 (`feat/local-e2e-demo-cowork`) | `make e2e-local`, hướng dẫn demo + seed, Cowork 0.1.9 có cầu nối native host | review + merge |

## 3. Chạy local (cụm kind `agentos`, cổng 8443)

```bash
bash infra/helm/bootstrap/install-all.sh          # dựng cụm (idempotent)
./scripts/deploy-fast.sh api worker ui-v2 bff     # đưa code mới vào pod
make e2e-local-quick                              # ~10′: golden2 · teach_byot · device1 · device2 · parity
make e2e-local                                    # thêm lane model thật: teach, kb
.venv/bin/python scripts/demo/seed_v3_demo.py     # dữ liệu demo tổng hợp
```

- Truy cập: thêm `127.0.0.1 agentos.test` vào `/etc/hosts`, mở `https://agentos.test:8443` (cert tự ký).
- User demo, từng use case, xử lý sự cố: **`docs/demo/agentos-v3-local-demo.html`**.
- Test backend PG-only: `AGENTOPS_TEST_PG_URL=… pytest services -n 4` (README §Tests). Harness đã tin được
  ở `-n 4` (TD-0511). 82 test đỏ có sẵn trên HEAD — so danh sách, không so con số.
- Cụm kind hay trả 504 (kindnet): `kubectl --context kind-agentos delete pod -n kube-system -l app=kindnet`,
  rồi restart `agentos-bff`. `make e2e-local` tự làm việc này.

## 4. Use case chạy end-to-end (bằng chứng ngày 2026-10-18/19)

| # | Use case | Bằng chứng |
|---|---|---|
| 1 | Xin nghỉ phép qua chat Cowork → phiếu tới người duyệt được giao | `scripts/golden2-leave.sh` 50/50 (đỏ khi lane > 5′ — TD-0578) |
| 2 | Dạy quy trình đối soát bằng chat → chạy thử → chọn nhân viên số → kích hoạt | Playwright `--project=teach` 5/5 lượt model thật |
| 3 | Người được giao chạy được, người ngoài 403 ở mọi cửa; phiếu duyệt đúng người | `scripts/e2e/teach_byot_e2e.py` 25/25 |
| 4 | BYOT: không dùng phiên của người khác, ca làm chờ đăng nhập rồi chạy tiếp | cùng script trên (o5) |
| 5 | 17 màn hình v2 trên Portal v3 | Playwright `--project=parity` 20/20 |
| 6 | Thiết bị (máy giả lập): liên kết, grant thư mục, thu hồi ≤5s, app sập không treo việc | `device_e2e.py` 48/48 · `device_browser_e2e.sh` 17/17 |

Chạy thử của Dạy việc dùng dữ liệu mẫu; chưa so báo cáo của quy trình vừa dạy với v2 trên file CI thật.

## 5. Việc đang dở — tiếp ngay

1. **Nối Chrome thật với Cowork 0.1.9** (app đã cài ở `/Applications`, native host CHƯA đăng ký):
   `chrome://extensions` → Developer mode → Load unpacked → `apps/cowork-extension/dist` → copy ID →
   `bash scripts/cowork/install-native-host.sh <ID>` → làm 6 kịch bản trong
   `docs/_handoff/cowork-real-machine-checklist.md`.
2. **Use case thật với file CI**: dạy lại "Đối soát sổ phụ MB" chỉ bằng chat → chạy thật → so với v2 bằng
   `scripts/v2_parity_run.py`.
3. **Dạy việc từ Cowork** (TB-2) — chưa có E2E.

## 6. Block

| Block | Ai gỡ |
|---|---|
| Responsible AI Checklist cho MR !1 (ADR-0071) | A |
| Môi trường CI/staging/prod + 2×H100 vLLM | DevOps — `docs/devops-deployment/agentos-v3-environment.html` |
| Ký số app Cowork (OQ-39) | mua cert Authenticode / Apple Developer ID |
| SSO công ty (OQ-41) — hiện dùng user demo clone từ v2 | IT/IAM |

## 7. Việc tiếp theo (đã đề xuất cho B, cần spec)

- **Màn "Thiết bị" trên Portal** (DE-2) — backend + Cowork đã có.
- **Gói tách file** đang chạm trần LOC: `routes_workflows.py`, `_synth_params.py`, `chat_worker_tools.py`,
  `routes_v2_setup_build.py`, `contract_validator.py` — kèm TD-0555 (`PUT /workflows` gán chủ trước cổng 409).
- **Model trên H100**: đổi embedding (e5-base, 512 token), thêm reranker thật, bake-off composer.
- Nợ P1 nổi bật: TD-0427 (13 route có prefix `/api/`), TD-0428 (OTel xuyên tầng), TD-0373/0382 (migration dở),
  TD-0579 (step thiếu `id` ⇒ run kẹt `running` — có 3 run đang kẹt trên cụm), TD-0578 (golden2 hết token).

## 8. Bản đồ tài liệu

| Cần gì | Ở đâu |
|---|---|
| Luật làm việc | `.kiro/steering/rules.md` |
| Trạng thái dự án | `docs/project/tracker.md` (+ `.html`) |
| Nợ / bug | `docs/techdebt/TECHDEBT.md` (tới TD-0579) |
| Spec + quyết định B | `docs/specs/v3-teach-byot.html`, `v3-device-execution.html`, `v3-stage3-unblock.html` (Changelog · Autonomous Decisions · Reviewer Log) |
| Log từng lát | `docs/_handoff/v3-stage3-unblock-*.md`, `v3-stage2-*.md`, `v3-fix-*.md` |
| Môi trường DevOps | `docs/devops-deployment/agentos-v3-environment.{md,html}` |
| Demo | `docs/demo/agentos-v3-local-demo.{md,html}` |
| ADR mới | `docs/roadmap/decisions/0071-merge-mr1-to-ci-before-rai-checklist.md` |

## 9. Lưu ý cho người làm tiếp

- `docs/architecture/**` có thay đổi vẽ lại sơ đồ **chưa commit** từ trước — hỏi B trước khi gộp hoặc bỏ.
- Cụm kind dùng chung giữa các agent/người: một `deploy-fast.sh` giữa lượt E2E sẽ làm đỏ vài lane.
- Model đang gọi qua FPT AI Marketplace (dữ liệu ra khỏi máy); chưa có vLLM tự host (TD-0306).
- Mở lại phiên agent này: `cd` vào repo rồi `kiro-cli chat --resume-id 57e1042f-67e1-4595-ae23-d4cd8c689838`.
