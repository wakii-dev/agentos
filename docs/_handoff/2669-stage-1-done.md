# 2669 — stage 1 done (deploy-eks chạy tay + environment dev-eks)

## File đã sửa
- `.gitlab-ci.yml` — `deploy-eks`: `rules` = điều kiện cũ + `when: manual` + `allow_failure: true`; thêm `environment: {name: dev-eks, url: https://ci-agentos.frt.vn}`; sửa 2 đoạn chú thích. `workflow:rules`, `close-merged-issues`, `resource_group: eks-dev`, `interruptible: false`, `tags`, `script`/`before_script`/`after_script` không đổi.
- `.kiro/steering/rules.md` (P8.1) · `CLAUDE.md` (dòng ~23) · `docs/specs/ci-deploy-eks.html` (Changelog + Context + R-1 + Design + Verification R-1/R-4).
- Grep "auto-deploy / tự deploy / tự động deploy" → sửa thêm: `docs/guide/ams-use-case-playbook.md` (dòng 73, 105, 137, 211, 214), `docs/guide/dc-kit-agentos.md` (dòng 212).
- Không sửa (nhắc "tự deploy" trong spec cũ, là lịch sử/ghi chú theo thời điểm): `docs/specs/{ui-i18n-en,approver-executor-split,access-request-chat-self-service,chat-run-result-tables}.html`. `scripts/ci/*` và `infra/eks/ci-deployer.yaml` không có chỗ nói sai.

## Quyết định allow_failure
Tài liệu GitLab (https://docs.gitlab.com/ci/yaml/ mục `allow_failure`): mặc định `true` cho manual job, **`false` cho job dùng `when: manual` trong `rules`**, `false` các trường hợp khác; `allow_failure: false` + manual = blocking manual job (pipeline "blocked"). Tiền đề của brief ("trong rules mặc định true") ngược với tài liệu ⇒ đặt `allow_failure: true` tường minh trong rule để pipeline push-vào-ci không kẹt "blocked".

## Exit gate
- `glab ci lint` → "CI/CD YAML is valid!" (python3 không có module `yaml` nên không chạy được lệnh yaml.safe_load).
- `bash scripts/check-status-sync.sh` → OK (rc=0).

## Chưa kiểm
- Hành vi thật sau merge: pipeline có nút Play, `close-merged-issues` vẫn tự chạy, người không có quyền bị từ chối ở `dev-eks` (cần merge #2669 rồi xem pipeline).
- Protected environment `dev-eks` đã tồn tại trên GitLab (theo brief, không kiểm qua API).
- `url:` host lấy từ `DEV_EKS_HOST` (đã nằm trong repo ở `scripts/lib/dev-eks.sh`).
