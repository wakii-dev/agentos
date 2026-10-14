# DevOps Runbook — Enable GitLab Runner + GitLab Pages for `frt-aix-bo`

**Owner request:** AgentOps team needs to preview hand-authored HTML docs (roadmap, ADRs, sprint plans/SDDs) directly from the GitLab UI. We have wired a `pages` job in [`.gitlab-ci.yml`](../../.gitlab-ci.yml) but the first pipeline (#31079) is stuck in `Pending` because no runner picks it up, and we are not sure whether the Pages daemon is enabled on the instance.

**Instance:** `https://git2.fptshop.com.vn`
**Project:** `frt-public-projects/aix-bo/frt-aix-bo` (default branch `main`)
**Pipeline url:** `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/frt-aix-bo/-/pipelines`

**Scope of this runbook:**
1. Provide at least one online GitLab Runner that can execute Docker-based jobs.
2. Enable the GitLab Pages daemon at instance level so the `pages` artifact gets served.
3. Verify end-to-end by re-running pipeline #31079 (or pushing a new commit on `main`) and confirming the published URL.

You can stop at step 1 if Pages daemon is already enabled (verifiable in the UI — see §3).

---

## 0. Prerequisites

- **SSH / sudo access** to the GitLab server VM (Omnibus install assumed; adjust paths if Helm/Kubernetes).
- **A Linux host** with Docker installed where the runner process can live. Can be the same VM as GitLab, a dedicated runner VM, or a Kubernetes pod. Recommend a separate VM with 2 vCPU / 4 GB RAM minimum for shared runner.
- **DNS control** over `*.git2.fptshop.com.vn` (or a chosen Pages subdomain) — needed only if Pages is published under a wildcard domain. Alternative: path-based serving under the existing GitLab hostname (see §2 Option B).
- **Admin account** on the GitLab UI.

---

## 1. Install + register a GitLab Runner

### 1.1. Verify what is already there (UI first — no shell needed)

1. Log in as admin.
2. Open **Admin Area** (wrench icon top-right) → **CI/CD → Runners**.
3. Check for any runner with a green `online` dot.
   - **If one exists** AND is an *Instance* (shared) runner → skip to §1.4 (just enable it for the project).
   - **If one exists but is project/group-scoped** to another project → still need to register a new one for shared use (or extend its `tag-list`).
   - **If no runner exists** → proceed to §1.2.

### 1.2. Install GitLab Runner (Docker executor)

On the chosen runner host:

```bash
# Pull and start the runner container (auto-restart on host reboot)
docker run -d --name gitlab-runner --restart always \
  -v /srv/gitlab-runner/config:/etc/gitlab-runner \
  -v /var/run/docker.sock:/var/run/docker.sock \
  gitlab/gitlab-runner:latest

# Sanity check
docker logs --tail 20 gitlab-runner
docker exec gitlab-runner gitlab-runner --version
```

> Mounting `/var/run/docker.sock` lets the runner spawn job containers via the host's Docker daemon (simplest setup). If your security policy forbids socket mounting, use the `docker-in-docker` (dind) executor or a Kubernetes executor — see §1.6.

### 1.3. Register the runner as an Instance runner

1. In the UI: **Admin Area → CI/CD → Runners → New instance runner**.
2. Set:
   - **Tags**: leave blank (or `docker,linux,shared`) — leaving blank lets the runner pick up untagged jobs (which is what our `.gitlab-ci.yml` produces).
   - **Run untagged jobs**: ✅ enabled.
   - **Lock to current projects**: ❌ disabled.
3. Click **Create runner** — GitLab shows a one-time **registration token** (starts with `glrt-...`).
4. On the runner host, register:

   ```bash
   docker exec -it gitlab-runner gitlab-runner register \
     --non-interactive \
     --url https://git2.fptshop.com.vn/ \
     --token <PASTE_glrt-XXXXXXXX_HERE> \
     --executor docker \
     --docker-image alpine:latest \
     --docker-pull-policy if-not-present \
     --description "shared-docker-runner-01"
   ```

5. Confirm in UI: **Admin Area → CI/CD → Runners** — new entry should show a green `online` dot within ~10 seconds.

### 1.4. Enable shared runners for the project (UI only)

1. Open the project: `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/frt-aix-bo`.
2. **Settings → CI/CD → Runners** → expand the section.
3. Toggle **"Enable shared runners for this project"** = ON.
4. Optional hardening: under **Group runners** / **Project runners**, disable any old project-scoped runner that is no longer needed.

### 1.5. Retry the stuck pipeline

1. Open `https://git2.fptshop.com.vn/frt-public-projects/aix-bo/frt-aix-bo/-/pipelines`.
2. Find pipeline **#31079** (commit `84b20e0`, branch `main`).
3. Click the row → click **Retry** on the `pages` job.
4. Expected: status transitions `pending → running → passed` in 30–90 seconds.
5. If it fails: open the job log and follow §4 Troubleshooting.

### 1.6. (Optional) Alternative executors

- **Kubernetes executor** — recommended if GitLab is already on k8s. Helm chart: `gitlab/gitlab-runner` from `https://charts.gitlab.io`. Set `runners.config.runners.kubernetes.image = "python:3.12-alpine"`.
- **Shell executor** — simplest but least isolated. Not recommended for shared use.
- **docker-in-docker** — needed if you cannot expose `docker.sock`; requires privileged container. See [GitLab dind docs](https://docs.gitlab.com/runner/executors/docker.html#use-docker-in-docker-with-tls-enabled).

---

## 2. Enable the GitLab Pages daemon (instance level)

### 2.1. Quick UI check first

Before doing any server work, check whether Pages is already enabled:

- Project sidebar → look for **Deploy → Pages**.
  - **If menu item exists** → daemon is enabled at instance level. **Skip §2.2 and §2.3** entirely. Go to §3 Verify.
  - **If menu item is absent** → daemon is not enabled. Proceed to §2.2.

Also check **Admin Area → Settings → Preferences → Pages**:
- If the "Pages" panel is missing entirely → daemon disabled.
- If panel exists but says "Pages is disabled" → daemon disabled.

### 2.2. Configure `gitlab.rb` on the GitLab server

SSH to the GitLab Omnibus VM. Edit `/etc/gitlab/gitlab.rb`:

#### Option A — Wildcard subdomain (canonical, recommended)

```ruby
##
## GitLab Pages
##
pages_external_url 'https://pages.git2.fptshop.com.vn/'
gitlab_pages['enable'] = true

# Re-use Let's Encrypt or the same cert as GitLab; or supply your own:
# gitlab_pages['external_https'] = ['0.0.0.0:443']
# gitlab_pages['cert'] = '/etc/gitlab/ssl/pages.git2.fptshop.com.vn.crt'
# gitlab_pages['cert_key'] = '/etc/gitlab/ssl/pages.git2.fptshop.com.vn.key'

# Optional: require sign-in to view Pages content (matches project visibility)
# gitlab_pages['access_control'] = true
```

**DNS required:** add a wildcard A/AAAA record `*.pages.git2.fptshop.com.vn → <GitLab VM IP>`. Each project gets a URL like `https://<group>.<root-pages-domain>/<project>/`, in our case `https://frt-public-projects.pages.git2.fptshop.com.vn/aix-bo/frt-aix-bo/` (exact subdomain layout depends on group nesting policy — verify after deploy).

#### Option B — Same hostname, path-based (no wildcard DNS)

```ruby
pages_external_url 'https://git2.fptshop.com.vn/'
gitlab_pages['enable'] = true
gitlab_pages['namespace_in_path'] = true
```

URL becomes `https://git2.fptshop.com.vn/-/<group>/<project>/`, e.g. `https://git2.fptshop.com.vn/-/frt-public-projects/aix-bo/frt-aix-bo/`. No DNS change needed, but does eat the `/-/` prefix on the main GitLab hostname (Pages reserves it).

### 2.3. Apply

```bash
sudo gitlab-ctl reconfigure          # rewrites configs
sudo gitlab-ctl restart gitlab-pages # restart only the pages daemon
sudo gitlab-ctl status gitlab-pages  # expect: run: gitlab-pages: (pid …)
```

Tail logs while testing:
```bash
sudo gitlab-ctl tail gitlab-pages
```

---

## 3. Verify (end-to-end)

Run through this checklist after §1 and §2 are done:

| # | Check | Where | Expected |
|---|-------|-------|----------|
| 1 | Runner is online | Admin Area → CI/CD → Runners | At least one runner with green `online` dot, `Last contact` ≤ 1 minute ago |
| 2 | Shared runners enabled for project | Project → Settings → CI/CD → Runners | "Enable shared runners for this project" = ON |
| 3 | Pages daemon up | (Admin VM) `sudo gitlab-ctl status gitlab-pages` | `run: gitlab-pages: (pid NNNN)` |
| 4 | Pages menu present | Project sidebar → Deploy | **Pages** menu item visible |
| 5 | Pipeline succeeds | Project → Build → Pipelines | Latest pipeline on `main`: `passed` (green) |
| 6 | Pages URL resolves | Project → Deploy → Pages | URL shown; opening it returns the auto-generated **index.html** listing Sprint 00–08 docs |
| 7 | Sprint doc opens | Click any sprint link from the index | The HTML doc renders (styled, not raw source) |

If all 7 pass → handoff complete. Reply to the AgentOps team with the Pages URL and close the task.

---

## 4. Troubleshooting

### Pipeline says `stuck` / `Pending`
- **Cause:** no runner is registered, or shared runners aren't enabled for the project, or the project's runner has tags that don't match the job (our job is untagged).
- **Fix:** revisit §1.3 and §1.4. Check `Admin Area → CI/CD → Runners` filter "Online".

### Job fails on `image: python:3.12-alpine`
- **Cause:** docker executor cannot pull images (no network egress, or registry mirror missing).
- **Fix:** verify the runner host can `docker pull python:3.12-alpine`. If your network blocks Docker Hub, configure a registry mirror or push the image to your internal registry and update `.gitlab-ci.yml` (`image: registry.git2.fptshop.com.vn/.../python:3.12-alpine`).

### `pages` job passes but URL returns 404
- **Cause:** Pages daemon is not actually serving, or DNS hasn't propagated.
- **Fix:**
  - `curl -I https://<pages-url>` — if connection refused → daemon down (`sudo gitlab-ctl restart gitlab-pages`).
  - `dig <pages-host>` — if NXDOMAIN → DNS missing (§2.2 wildcard or switch to Option B).
  - Check Pages logs: `sudo gitlab-ctl tail gitlab-pages` while curling.

### `pages` job passes but page renders raw HTML / mojibake
- **Cause:** wrong Content-Type. The GitLab Pages daemon uses MIME from file extension; `.html` should always be `text/html; charset=utf-8`. If you see this, contact us — likely a build-script bug, not infra.

### Cannot SSH to GitLab VM (managed service)
- If GitLab is hosted as a managed service and you don't have shell access, §2 must be raised with whoever owns the VM. Open a ticket with them and quote this runbook.

---

## 5. Rollback / maintenance

- **Stop the runner**: `docker stop gitlab-runner` (queued jobs go back to `pending`).
- **Disable Pages without uninstalling**: set `gitlab_pages['enable'] = false` in `gitlab.rb` → `sudo gitlab-ctl reconfigure`. Existing artifacts stay in `/var/opt/gitlab/gitlab-rails/shared/pages/`.
- **Rotate runner token**: Admin Area → CI/CD → Runners → select runner → **Reset token**. Update `docker exec gitlab-runner gitlab-runner register --token=<new>` on the host.
- **Upgrade runner**: `docker pull gitlab/gitlab-runner:latest && docker rm -f gitlab-runner && <re-run docker run from §1.2>`. Config in `/srv/gitlab-runner/config` survives.

---

## 6. Acceptance criteria (handoff back to AgentOps)

DevOps should reply with:

1. **Runner ID** (visible in Admin Area → CI/CD → Runners) + which host it runs on.
2. **Pages URL** for the project (from Project → Deploy → Pages).
3. **Confirmation** that pipeline #31079 (or a later pipeline on `main`) is green and the URL renders the index page.
4. Any deviation from this runbook (e.g. used Kubernetes executor instead of Docker, path-based Pages instead of wildcard) so we can update our `.gitlab-ci.yml` accordingly.

## 7. Contact

- **Requester:** HO AgentOps team (`@khoipd`)
- **Related files in repo:**
  - [`.gitlab-ci.yml`](../../.gitlab-ci.yml) — the `pages` job definition
  - [`scripts/build_pages.py`](../../scripts/build_pages.py) — builds the `public/` artifact
  - [`docs/_review/SENIOR_REVIEW_SIGNOFF.md`](../_review/SENIOR_REVIEW_SIGNOFF.md) — context on the doc set being published
- **Original stuck pipeline:** #31079, commit `84b20e0`, branch `main`

---

# Nightly Portal Integration (GitHub Actions)

File: `.github/workflows/nightly-portal.yml`

## Required Secrets (GitHub → Settings → Secrets and variables → Actions)

| Secret | Description | Example |
|--------|-------------|---------|
| `FRTAI_PORTAL_USER` | E-invoice portal login username | `finance.lead@frt.vn` |
| `FRTAI_PORTAL_PASS` | E-invoice portal login password | (from Finance team) |

## How it works

- **Schedule**: Daily at 05:00 ICT (cron `0 22 * * *` UTC)
- **Trigger**: Also manual via `workflow_dispatch`
- **Test**: `pytest services/tests/test_browser_worker_evidence.py -v -k "real_portal"`
- **Env**: `AGENTOPS_BROWSER_LIVE=1` enables real Playwright browser
- **On failure**: GitHub Actions error annotation + job fails (visible in Actions tab)

## Setup steps

1. Get portal credentials from Finance team (e-invoice portal admin)
2. Go to GitHub repo → Settings → Secrets and variables → Actions
3. Add `FRTAI_PORTAL_USER` and `FRTAI_PORTAL_PASS` as repository secrets
4. Verify: trigger workflow manually via Actions → "Nightly Portal Integration" → "Run workflow"
5. Check logs: test should pass if portal is reachable and credentials are valid

## Troubleshooting

- **Test skipped**: `AGENTOPS_BROWSER_LIVE` not set or credentials missing → check secrets
- **Playwright timeout**: Portal may be down or network blocked → check portal status
- **Auth failure**: Credentials expired or changed → update secrets
