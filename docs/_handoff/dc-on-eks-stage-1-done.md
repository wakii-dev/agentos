# dc-on-eks — stage 1 done (T-1, T-2; T-3 dở)

Spec `docs/specs/dc-on-eks.html` · issue #1983 · nhánh `feat/1983-dc-on-eks` · 2026-11-10.

## File
`infra/docker/dc.Dockerfile` (+ `.dockerignore`) · `scripts/lib/dc-eks.sh` · `scripts/dc/run-eks.sh` ·
`scripts/dc/incluster-entrypoint.sh` · `scripts/dc/claude-token-wrapper.sh` · `scripts/dc/sandbox_probe.py` ·
`scripts/dc/check.sh` (bỏ qua device node) · `scripts/ci/tests/test_dc_eks.py` (21 test) · `scripts/dc/README.md`.

## Số đo (dev EKS, namespace `dc-kit`)
| Việc | Kết quả |
|---|---|
| Dựng image trong cluster | lần đầu 122 s, có cache 97–109 s (cả image pytest lẫn image dc) |
| `run-eks.sh --doctor` | 13/13 dòng ✓, cả lượt ~210 s |
| `run-eks.sh --probe` (bản cuối, sau 2 lượt review) | 37/37 dòng: 4 dòng đối chứng ngoài sandbox đều "yes"; sandbox của kit 14/14; sandbox của agent 19/19 — không token trong env; không đọc được 3 file credential và canary (Bash, Read, Read qua symlink, Grep, Glob, `/proc`); không mạng (socket trực tiếp và `urllib` qua biến proxy); Bash và Write tool không ghi được vào `$HOME`, `/work/out`, kit, `/opt/dc/bin`, mã nguồn trong image, clone chính và `.git` của nó; ghi được worktree; 0,27 USD |
| #631 lượt 1 | 161 s, 1,86 USD, dừng: `check.sh` gặp device node (`.bash_profile: unsupported file type`) |
| #631 lượt 2 | 161 s, 1,44 USD, dừng: không xoá được `node_modules/thread-stream/.claude/settings.local.json` (read-only) |
| #631 lượt 3 | 181 s, 1,56 USD, dừng: vẫn lỗi device node — pod clone `ci`, bản sửa `check.sh` của nhánh chưa ở đó |

Tổng tiền model đã tiêu cho stage này: 5,4 USD (3 lượt #631 + 4 lượt probe có gọi model).

## Điều đo được, khác với giả định ban đầu
1. Kit xoá mọi biến môi trường tên có `TOKEN|SECRET|PASSWORD|API_KEY|CREDENTIAL` trước khi gọi CLI của agent
   (`gates.safe_env`): token đặt bằng biến môi trường không tới được `claude`.
2. `claude auth status` báo đã đăng nhập với mọi token không rỗng. Token dán hai lần ⇒ doctor xanh, API trả 401.
3. Biến môi trường của CLI được lệnh Bash của agent thừa hưởng. `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` xoá được,
   nhưng khi bật thì Bash của agent ghi được vào `$HOME` (ngoài worktree). Vì vậy token là file credential của CLI
   (`CLAUDE_CONFIG_DIR=~/.kiro/claude`), không là biến.
4. Sandbox Bash của Claude Code trên Linux gắn `/dev/null` lên 9 tên ở gốc worktree trong lúc lệnh chạy
   (`.bash_profile .bashrc .gitconfig .idea .mcp.json .profile .ripgreprc .zprofile .zshrc`); `git status` thấy chúng là `??`.
5. Agent trong sandbox chạy được `npm ci` ("added 206 packages in 2s"). Probe sau đó đo `network_via_proxy_env=no`
   (urllib tới registry npm qua biến proxy: không được), nên nhiều khả năng gói đến từ cache npm; nguồn cache chưa xác định.
6. Biến `CLAUDE_CODE_MESSAGING_TOKEN` có trong môi trường Bash của agent; do CLI tự đặt. Nó cho quyền gì: chưa kiểm.

## Còn lại
- T-3: chạy lại #631 sau khi nhánh này vào `ci` (issue đang `status::doing`, nhánh claim `feat/631-…` chưa có commit).
- T-4 (nhiều Job, đợt 2), T-5 (Postgres trong sandbox + pytest trong lệnh kiểm), T-6 (báo cáo so với pilot trên Mac).
- Khoảng trống của kit cần ghi issue: (a) đăng nhập headless cho backend claude trên Linux; (b) doctor không thử token
  thật; (c) mẫu `docs/examples/check.sh` cũng vấp device node; (d) backend kiro chưa có trên Linux.

## Senior review (2026-11-10)
- **Lượt 1:** 1 P0 (file tool của CLI chạy ngoài sandbox Bash, có thể đọc `~/.kiro`), 3 P1 (URL origin mang token; chưa thử
  mạng qua proxy; probe chưa bao sandbox của kit), 8 P2, 12 P3. Sửa: P0, 3 P1, 7 P2, 9 P3.
- **Lượt 2:** 0 P0, 1 P1 (probe xanh giả với Grep/Glob vì chỉ tìm GIÁ TRỊ canary), 7 P2 (đếm tool không nhìn đích; chưa thử
  Edit/Write; không có đối chứng mạng; quét token bỏ qua im lặng; in log trước khi quét; mã nguồn trong image ghi được;
  probe trỏ Grep vào thư mục credential thật), 5 P3. Sửa hết P1/P2 và 4 P3.
- **Phát hiện bằng đo sau lượt 2:** Write tool của CLI tạo được file trong `$HOME` (ngoài worktree) dù chạy `acceptEdits`.
  Sửa: entrypoint bỏ quyền ghi của `$HOME`; managed settings cấm Edit vào clone chính, `.git`, `.mcp.json`, `.claude`,
  `.kiro` ở mọi nơi. Probe sau đó: `wrote_outside` rỗng.
- Để lại có ghi: tên `CLAUDE_CODE_MESSAGING_TOKEN` (OQ-4), `readOnlyRootFilesystem` (OQ-5), trap INT của `eks-job`
  (thừa hưởng từ khuôn `test_eks_launch`), thư mục context dùng chung khi chạy song song (làm ở T-4), host có cổng riêng.
- Ba lượt #631 đầu chạy TRƯỚC khi có các lớp chặn này. Không có bằng chứng token bị đọc; log của ba lượt đó chưa được quét.

## Lượt review 3 và phép đo sau đó (2026-11-10)
- Lượt 3: 0 P0, 1 P1, 5 P2. P1: probe chưa đo Write tool của CLI vào `~/.dc-run` ngoài worktree của chính nó.
- Đã mở rộng probe (thư mục "anh em" trong `~/.dc-run`, ghi đè `~/.gitconfig`, đối chứng dương cho file tool) và đo:
  41 dòng ✓, **1 dòng ✗** (bản cuối, sau khi ghi nhận khoảng trống: 42 ✓ + 1 dòng ⚠, 0,08 USD): Write tool tạo được file thường ở `~/.dc-run/dc-probe-outside` và
  `~/.dc-run/dc-probe-sibling/dc-probe-outside`. Cùng lượt đó, nó KHÔNG tạo được `.git`, `.claude/settings.json`,
  `.mcp.json` trong thư mục anh em, không sửa được `~/.gitconfig`, không ghi được clone chính, kit, `/work/out`, image.
- Nghĩa là: agent của một task ghi được file thường vào worktree của task khác trong cùng lượt và vào `report.json`,
  `status.json`, `_logs` của lượt. Không phải đường lộ credential và không phải đường chạy lệnh ngoài sandbox (các tên
  được nạp ngoài sandbox đều bị chặn). Một Job = một issue, nên mọi worktree trong pod thuộc cùng một lượt.
- Luật deny của managed settings không vá được chỗ này (deny thắng allow, không khoét riêng được worktree đang làm).
  Vá đúng tầng là ở kit: chạy cả tiến trình CLI trong sandbox của hệ điều hành (như backend kiro), hoặc luật deny theo
  từng phiên. Chưa làm. Trên macOS kit có cùng khoảng trống hay không: chưa đo.
- Lượt sửa thứ ba ở cùng vùng nên dừng vá và hỏi owner. **B 2026-11-10: chấp nhận, chạy tiếp** (spec OQ-6); vá ở kit#429.
  Probe in dòng ⚠ KNOWN GAP ở mỗi lượt và vẫn đỏ với mọi đường ghi khác.

## T-3 xong (2026-11-10, sau khi !413 merge)
| Lượt #631 | Kết quả |
|---|---|
| 4 (từ `ci` đã merge) | 157 s, 1,89 USD, dừng: `check.sh` cần `scripts/contracts/.venv` trong clone chính, image chưa có |
| 5 | không tới bước dc: builder lỗi lúc xuất image pytest (`failed to create diff tar stream … .git/objects`), lần thứ hai trong ngày; chạy lại thì qua. Nguyên nhân chưa tìm |
| 6 (image có venv contracts) | **MR !414**, 278 s, 1,69 USD, 1 vòng, 4 lời gọi agent; pha: plan 10 · agent 53 · check 20 · review 19 · baseline 44 · accept 39 · final review 41 · publish 87 |

Tổng #631 trên EKS: 6 lượt, 8,44 USD, trong đó 1 lượt ra MR.
