# Code-gen sandbox runner image (agent-fidelity spec, R-08).
#
# Minimal image that runs ONE piece of LLM-authored Python inside a
# gVisor-isolated, network-denied Job pod. The harness performs a fail-closed
# isolation self-check before executing anything (see harness.py). Built slim +
# non-root; carries pandas so generated data logic can run.
#
# Build:  not wired on dev EKS yet (no build step / ECR repo for it). When it is, build it
#         in-cluster with scripts/lib/eks-builder.sh (eks_build_push, rule G13) — never on
#         the laptop and never with a local cluster load.
FROM python:3.12-slim

# Deterministic, no bytecode writes, no pip cache.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Data libraries the generated code may use. Pinned for reproducibility.
RUN pip install --no-cache-dir "pandas>=2.2,<4" "numpy>=1.26"

# The harness lives at /runner/harness.py (matches build_gvisor_job_manifest).
RUN mkdir -p /runner /work && chown -R 65534:65534 /work
COPY infra/codegen-sandbox/runner/harness.py /runner/harness.py

# nobody — matches the pod securityContext runAsUser: 65534.
USER 65534:65534
WORKDIR /work

ENTRYPOINT ["python", "/runner/harness.py"]
