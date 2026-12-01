# scripts/dc — Digital Coder kit (dc) trên AgentOS

Spec `docs/specs/dc-pilot.html` · ADR-0101 · cấu hình `.dc.toml` ở gốc repo.

Hướng dẫn cho cả team (viết ticket Jira, duyệt kế hoạch, review MR, máy vận hành Linux, demo AG-89):
[`docs/guide/dc-kit-agentos.md`](../../docs/guide/dc-kit-agentos.md). File này là phần vận hành chi tiết.

dc nhận một issue GitLab, tự lập kế hoạch, code, kiểm, review rồi mở MR vào `ci`. dc **không merge**.
Merge bằng squash, tiêu đề conventional commit: phiên vận hành tự merge khi đủ 4 điều kiện của ADR-0101,
thiếu một điều kiện thì người merge.

## Của kit, và riêng của AgentOS

Kit dc là repo riêng, dùng chung cho nhiều dự án. Repo này chỉ giữ phần nối dây của AgentOS. Thiếu gì dùng chung thì
mở issue ở repo kit, không vá riêng ở đây.

| Của kit (không chép vào repo này) | Riêng AgentOS (thư mục này + `.dc.toml`) |
|---|---|
| `dc.run`, `dc.fleet`, `dc.status`, `dc.doctor`; lập kế hoạch, review, mở MR | `.dc.toml`: lệnh kiểm, nhánh `ci`, trần chi phí |
| Sandbox cho code agent viết: macOS và Linux (bubblewrap, từ kit#424) | `check.sh`: gọi `.githooks/pre-commit` của repo, ruff, vitest ui-v2, bff, contracts |
| Các cổng: file khoá, file rủi ro, secret, nới test | Vùng cổng của repo (`GATE_RE` trong `check.sh`) |
| Mẫu lệnh kiểm chạy hook trên diff nhánh (`docs/examples/check.sh` của kit, từ kit#422) | `generate.sh`: gọi `scripts/contracts/gen.sh` |
| Tài liệu "áp dụng cho dự án mới" (`docs/onboarding.md` của kit) | `metrics.py`: số đo theo MR/issue của GitLab và `test-eks` |
| Thiết kế chạy trên cluster (`docs/ci-eks.md` của kit) | ADR-0101: ai được merge; pytest trên EKS sau MR |

`check.sh` ở đây là bản gốc mà mẫu của kit được rút ra: phần dựng thư mục git tạm, vùng cổng, link phụ thuộc và tóm tắt
lý do đỏ giống nhau; phần ruff / vitest / bff / contracts là của riêng AgentOS. Sửa phần chung thì sửa ở kit trước rồi
đưa về đây. `metrics.py` còn tự suy một số trường mà `report.json` của kit chưa ghi (kit#420); khi kit có thì bỏ phần đó.

### Chạy dc trên dev EKS (spec `docs/specs/dc-on-eks.html`)

dc chạy trên cụm bằng lớp cluster của kit (`cluster/`, kit#434), không bằng script của repo này. Lệnh của kit chạy từ
clone kit trên Linux/WSL2 (kit không import được trên Windows), cấu hình dự án ở `dc-project.toml` của người vận hành.

- **Luồng Jira**: CronJob `dc-flow-agentos-5b72ba` (namespace `dc-kit`, 5 phút một lần, từ 2026-11-23). Ticket Jira
  project AG gắn nhãn `dc` → kế hoạch → issue GitLab → Job pha 2 → MR vào `ci`. Mọi agent chạy backend `kiro`
  (`DC_BACKEND_LOCK`). Cấu hình đang chạy: ConfigMap `dc-flow-agentos-5b72ba-config`; đổi bằng
  `python3 -m cluster.flowcron --config <dc-project.toml> apply`.
- **Một hay nhiều issue**: `python3 -m cluster.launch` (một issue) và `python3 -m cluster.batch --max-parallel <k>
  --batch-usd <trần>` (mỗi issue một Job); tham số ở `--help` và `docs/ci-eks.md` mục 9 của kit.
- Pod clone nhánh `ci` từ GitLab: thay đổi ở `check.sh` hay `.dc.toml` chỉ có hiệu lực sau khi merge.
- **Postgres cho lệnh kiểm** (#2568): bước 4 của `check.sh` chạy pytest cho các file test liên quan tới diff khi lượt
  chạy có Postgres (`DC_SERVICE_DIR`, sidecar của kit#445). `cluster.launch`/`cluster.batch` cho sidecar bằng
  `--service-image postgres=<ref>@sha256:<digest>`; CronJob thì chưa (`cluster.flowcron` của kit chưa có khoá image
  service), nên `.dc.toml` chưa khai `services = ["postgres"]`: khai sớm thì mọi Job pha 2 dừng `SidecarError`.
  Sidecar phải là Postgres có pgvector, và image Job phải có gói của bộ test (image nền mặc định của kit thì không): #2584.
- Chưa có: toolchain Rust của `contracts/` trong image Job (issue đổi hợp đồng vẫn chạy trên máy người vận hành; #2584).
- **Không còn dùng** (giữ để tra cứu T-1..T-3, không bảo trì): `run-eks.sh`, `incluster-entrypoint.sh`,
  `claude-token-wrapper.sh`, `sandbox_probe.py`, `scripts/lib/dc-eks.sh`, `infra/docker/dc.Dockerfile`. Kit đã
  mang image, entrypoint, probe và khuôn Job vào `cluster/`.

| File | Việc |
|---|---|
| `check.sh` | Lệnh kiểm của dc (`check`; thêm `--accept` là `accept`). Chạy lại nguyên `.githooks/pre-commit` trên diff của nhánh, ruff và vitest chỉ chặn lỗi mới so với merge-base, chặn diff chạm vùng cổng. |
| `checklib.py` | Phép so "mới so với merge-base" cho ruff, vitest và pytest; chọn file pytest liên quan tới diff (#2568). |
| `generate.sh` | Sinh lại client khi nguồn contract đổi: `contracts/` hoặc file Python sở hữu schema mà bước G của hook theo dõi (gọi `scripts/contracts/gen.sh`). |
| `metrics.py` | Gom số đo của một lượt và số nền của dự án. |
| `run-eks.sh` | Chạy dc cho một issue thành một Job trên dev EKS (`--doctor`, `--probe`). Job do `scripts/lib/dc-eks.sh` dựng. |
| `incluster-entrypoint.sh` | Lệnh chính của pod: nhận credential từ init container, clone kit + repo, doctor, `dc.run`, trả kết quả. |
| `claude-token-wrapper.sh` | `claude` của image: trỏ CLI vào file credential dưới `~/.kiro`; không đặt token vào môi trường. |
| `sandbox_probe.py` | Gọi agent như kit gọi và kiểm lệnh Bash của nó với tới được gì; đỏ khi một dòng sai. |

## Chuẩn bị máy (một lần)

Clone riêng cho dc, không dùng checkout đang làm việc, không đặt trong thư mục tạm:

```bash
git clone <url repo> ~/.dc-fleet/agentos-1 && cd ~/.dc-fleet/agentos-1
(cd services/ui-v2 && npm ci) && (cd services/bff && npm ci) && bash scripts/contracts/install.sh
python3 -m dc.doctor --repo ~/.dc-fleet/agentos-1     # chạy từ thư mục của kit; mọi dòng phải ✓
```

Worktree của dc không có `node_modules`; `check.sh` link từ clone này, mỗi gói một link.

## Chạy một issue

1. Rà issue: không có ai đang làm (status, người được gán, nhánh/MR mở, milestone của spec đang mở);
   file nêu trong mô tả còn trên `origin/ci`; mô tả nêu file và cách biết đã xong.
2. Nhận việc: `bash scripts/gitlab/claim.sh <n> --no-worktree`.
3. Từ thư mục của kit: `python3 -m dc.run --repo ~/.dc-fleet/agentos-1 --from-issue <n>`.
   Theo dõi: `python3 -m dc.status --watch`.
4. MR có đổi Python: chạy pytest vùng ảnh hưởng trên EKS cho cả merge-base và nhánh MR, so **danh sách**
   test đỏ, ghi kết quả vào MR (note bắt đầu bằng `[dc-pilot]`): `bash scripts/test-eks.sh <các file test>`.
5. Ghi số đo: `python3 scripts/dc/metrics.py run ~/.dc-run/<run> --repo ~/.dc-fleet/agentos-1 --ledger <sổ đo>.jsonl`.
   Chạy lại sau khi MR được merge để cập nhật dòng của lượt đó; `git -C ~/.dc-fleet/agentos-1 fetch origin`
   trước, vì cỡ diff và số sau merge đọc từ `origin/ci` của clone (script không tự fetch).

## Lệnh kiểm làm gì

- Đo diff từ merge-base với `origin/ci` tới cây đang có trên đĩa (kể cả thay đổi chưa commit). Diff gồm
  mọi file dc sẽ commit: file mới, symlink mới, file bị xoá, đổi tên (tính là xoá + thêm), đổi kiểu.
  Chỉ bỏ ra đúng các thư mục dc không bao giờ commit (`node_modules`, `.venv`, `__pycache__`,
  `.pytest_cache`, `.cache`, `.npm`, `.pnpm-store`) và file `.gitignore` đã loại.
- **Vùng cổng** (hook, CI, `scripts/dc/`, `scripts/gitlab/`, `scripts/contracts/`, `scripts/lib/`,
  `scripts/hooks/`, `infra/`, `.kiro/`, `CLAUDE.md`, `Makefile`, `.dc.toml`, script quét, mọi
  `scripts/check*` và `scripts/lint-*` mà hook gọi, file baseline `scripts/.*.tsv|json`, cấu hình công cụ
  như `package.json`, `package-lock.json`, `.npmrc`, `pyproject.toml`, `requirements*.txt`, `Cargo.*`,
  `tsconfig*.json`, `eslint/vite/vitest/playwright.config.*`, `vitest.workspace.*`): diff chạm vào là
  đỏ và lệnh kiểm dừng ngay, không chạy bước nào từ worktree đó. Người sửa các file này.
- **Không chạy mã chưa ai rà**: dc không commit `node_modules`, `.venv`, `__pycache__` nên không ai thấy
  nội dung của chúng. Mỗi lượt, thư mục `node_modules` được link trong worktree bị dọn về đúng các link
  tới clone chính; có `.venv` ở gốc worktree là đỏ; Python đọc bytecode ở thư mục tạm, không đọc
  `__pycache__` của worktree, và không import module nằm cạnh script cổng hay ở thư mục đang đứng
  (`PYTHONSAFEPATH`, cần Python 3.11 trở lên): file mới `scripts/json.py` không thay được thư viện chuẩn.
- **Cổng của repo**: `.githooks/pre-commit` chạy nguyên bản với một thư mục git tạm, không ghi vào thư mục
  git thật. Sửa luật thì sửa hook, không sửa ở đây.
- **Lỗi có sẵn** trên `ci` không chặn: ruff so theo (file, mã, nội dung); vitest so danh sách test đỏ với
  cùng các file test chạy trên cây merge-base. Không skip, không ghim danh sách đỏ. vitest thoát khác 0
  mà không có test đỏ (lỗi ngoài test, vd unhandled rejection) là đỏ.
- Thoát 0 đạt · 1 có cổng đỏ · 2 không chạy được (thiếu công cụ, thiếu `node_modules` ở clone chính).

Lệnh kiểm đỏ giả (hết giờ, thiếu quyền ghi) thì sửa script này qua MR do người làm; không nới cổng.

Giới hạn đã biết (người duyệt MR cần nhìn): dữ liệu cổng đọc (`contracts/naming-map.json`,
`scripts/fe-i18n-rules.json`, `docs/reports/error-contract-inventory.json`) không thuộc vùng cổng: diff sửa
chúng vẫn xanh, MR có mục "Gate/infra touched" (`gate_paths` trong `.dc.toml`). Mã mà file cấu hình nạp vào
(`scripts/build-fe-i18n.mjs` và `src/lib/buildAssetNames` trong `vite.config.ts` của ui-v2, `src/test/setup.ts`)
cũng không thuộc vùng cổng. File `.py` đổi tên thì mọi lỗi ruff của nó tính là mới.

## Số đo

`metrics.py run` ghi một bản ghi JSON mỗi lượt: kết quả (`no_mr`, `mr_open`, `merged`, `mr_closed`), thời
gian theo pha, số vòng và lý do trượt của từng task, USD, số lần gọi agent, phát hiện review theo mức, cỡ
diff, file đổi mà issue không nêu, commit thêm sau khi mở MR, nhận xét của người, giờ từ mở tới merge.
Sau merge: commit `fix`/`revert` trên `origin/ci` chạm cùng file, tạo sau lúc merge và trong 7 ngày
(`complete` là `false` khi chưa hết 7 ngày). Đổi tên file tính là xoá + thêm, như lệnh kiểm.
`metrics.py baseline --since <ngày>` in các số tương ứng của cả dự án để so.

Ba thứ không file hay API nào có thì người vận hành ghi vào một file JSON và truyền `--operator <file>`;
không ghi thì bản ghi để `null` (chưa đo):

```json
{"interventions": [{"kind": "issue_edit", "note": "sửa mô tả trước khi chạy"}],
 "gate_blocks": [{"gate": "loosen", "false_block": true, "note": "đổi assertion theo đúng issue"}],
 "eks": {"command": "bash scripts/test-eks.sh services/tests/test_x.py", "secs": 300,
         "base_red": [], "branch_red": []}}
```

Note mà phiên vận hành ghi lên MR (kết quả pytest EKS) bắt đầu bằng `[dc-pilot]` để không bị tính là
nhận xét của người duyệt.
