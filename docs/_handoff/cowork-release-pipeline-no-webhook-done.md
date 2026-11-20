# cowork-release-pipeline — no GitLab webhook (2026-11-20)

B decided: job `cowork-release-ci` is NOT triggered by a GitLab webhook. It is started by Build with
Parameters like the company's other jobs (a person, the OneClick portal, or the CI account `rai`) and
does not run by itself on merge. Jenkinsfile logic is unchanged (comments only): a `UserIdCause`
build always runs; the `changeset` / `COWORK_TRIGGER_PATHS` condition stays and only matters if a
trigger is added later.

| File | Before | After |
|---|---|---|
| `docs/specs/cowork-release-pipeline.html` | R-5(a) "Webhook GitLab -> Jenkins khi push/merge vao ci"; diagram label "webhook · danh sach §13"; Design "Kich hoat: webhook GitLab"; table row "Push/merge vao ci: webhook"; D-15 "webhook GitLab"; R-13 "tac gia commit cua webhook"; the shared-build-job note "webhook khi merge" | Build with Parameters (nguoi, OneClick, `rai`), khong dung webhook, khong tu chay khi merge; changeset chi co tac dung neu them trigger sau nay; new Changelog row + Reviewer Log Pass 8 appended |
| `docs/devops-deployment/cowork-release-d2-d3-guide.md` | 2.2 item 1 "bat webhook GitLab" | "khong bat webhook GitLab" + Build with Parameters wording |
| `docs/devops-deployment/cowork-release-pipeline.md` | A1 table: webhook row + merge-no-change row | Build with Parameters row (always runs); merge row = no build, no webhook |
| `docs/devops-deployment/cowork-updates-runbook.md` | "webhook khi merge vao ci" | Build with Parameters wording |
| `.kiro/steering/rules.md` (P8.1 only) | "gọi webhook tới job ... chỉ build khi commit đổi file Cowork" | Build with Parameters wording |
| `CLAUDE.md` | "GitLab webhook on ci" | Build with Parameters, no webhook, never runs on merge |
| `infra/jenkins/cowork-release-ci.Jenkinsfile` | 3 comments about webhook | comments only |
