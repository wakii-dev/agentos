# agentops-browser-worker — Playwright `run-server` browser POOL image.
#
# CONTEXT: company-CI (oneclick) builds THIS Dockerfile (catalog/bo: HOST_LOCATION
# infra/browser-worker, IMAGE_NAME agentops-browser-worker) with the repo root as the
# build context, then deploys it via the shared generic chart. We cannot change that
# build/chart wiring from our repo, so the image MUST be correct on its own. This file
# was previously a DEPRECATED playwright/python:v1.49.1 stub whose chromium no longer
# matched the pinned 1.59.0 driver ("Executable doesn't exist at
# chromium_headless_shell-1217"); it is now a faithful mirror of infra/docker/
# worker.Dockerfile — the SAME proven browser-pool image — with run-server as CMD.
# See docs/specs/browser-worker-deploy-codeside-fix.html.
FROM harbor.frt.vn/frt/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

# tini reaps the zombie `[chrome-headless] <defunct>` children run-server orphans
# (it does not wait() its browser subprocesses). curl/libpq for parity with worker.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl tini \
    && rm -rf /var/lib/apt/lists/*

# requirements.txt is the SoT for the pinned playwright (1.59.0) → the run-server CLI
# and the chromium revision that matches the client the API connects with. Copy only
# requirements first so the heavy pip/playwright layers stay cached on code changes.
COPY services/requirements.txt /app/services/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/services/requirements.txt

# Non-root pool user (spec browser-record-multiuser-isolation R-3), identical to
# worker.Dockerfile: install chromium into a uid-1000-owned path so the pool can drop
# root. `--with-deps` apt-installs chromium's runtime libs (needs root); the browsers
# land under PLAYWRIGHT_BROWSERS_PATH so the runtime user finds them.
RUN groupadd --gid 1000 pooluser \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin pooluser \
    && mkdir -p /opt/pw-browsers \
    && chown -R 1000:1000 /opt/pw-browsers
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
RUN PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers playwright install chromium --with-deps \
    && chown -R 1000:1000 /opt/pw-browsers

COPY services /app/services
COPY templates /app/templates
COPY policies /app/policies

# App files readable by the non-root runtime user (uid 1000).
RUN chmod -R a+rX /app

ENV PYTHONPATH=/app

# tini as PID1 reaps zombie chromium children (k8s equivalent of Docker `--init`,
# which Playwright's Docker guidance recommends "to prevent zombie processes").
# IMPORTANT k8s semantics: a container that sets `command:` REPLACES this ENTRYPOINT
# (tini is dropped). The correct chart passes run-server via `args:` (CMD), keeping
# tini. The shared oneclick overlay instead sets `command: [... python -m
# services.runtime.browser_worker]` — so the module's __main__ re-execs tini itself
# (services/runtime/browser_worker.py:_exec_browser_server). Either path keeps tini.
ENTRYPOINT ["/usr/bin/tini", "--"]

# Drop to the non-root pool user; run-server launches headless chromium fine as
# uid 1000 with browsers under /opt/pw-browsers. tini reaps fine as non-root PID1.
USER 1000:1000

# Default CMD = the browser-server pool (port/clients mirror the chart defaults). The
# shared overlay overrides this with its own command (handled by __main__ above); this
# CMD is the correct behaviour for any deploy path that does NOT set command.
CMD ["playwright", "run-server", "--host", "0.0.0.0", "--port", "9333", "--max-clients", "16"]
