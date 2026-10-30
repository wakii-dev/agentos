# Bitnami PostgreSQL + pgvector — preserves the Bitnami image layout the
# postgresql Helm chart depends on (/opt/bitnami, uid 1001, custom entrypoint),
# while compiling the `vector` extension against the in-image PG headers.
#
# The PG major is a BUILD ARG (one Dockerfile, two images):
#   kind (default)  bitnamilegacy/postgresql:16.4.0-debian-12-r0  -> tag 16.4-pgvector<v>
#   dev EKS         bitnamilegacy/postgresql:17.6.0-debian-12-r4  -> tag 17.6-pgvector<v>
# EKS runs 17 for parity with CI (PostgreSQL 17.5) because it holds a mirror of the CI
# data (spec dev-env-eks R-10); install-all.sh passes BITNAMI_BASE for --target eks.
# 17.6.0-debian-12-r4 is the newest 17.x in the frozen bitnamilegacy catalogue (Docker
# Hub API, 2026-10-30; amd64+arm64). pgvector pinned for reproducibility (5-year horizon).
# See docs/specs/pgvector-image-enablement.html (Track A).
ARG BITNAMI_BASE=bitnamilegacy/postgresql:16.4.0-debian-12-r0
FROM ${BITNAMI_BASE}

USER root
ARG PGVECTOR_VERSION=v0.8.7
# OPTFLAGS="" drops -march=native so the build is portable across CPUs (Context7
# pgvector docker guidance). Compile with Bitnami's pg_config so the .so/.control
# land in /opt/bitnami/postgresql/{lib,share/extension}.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git build-essential ca-certificates \
 && git clone --branch ${PGVECTOR_VERSION} --depth 1 https://github.com/pgvector/pgvector.git /tmp/pgvector \
 && cd /tmp/pgvector \
 && make OPTFLAGS="" PG_CONFIG=/opt/bitnami/postgresql/bin/pg_config \
 && make install PG_CONFIG=/opt/bitnami/postgresql/bin/pg_config \
 && cd / \
 && rm -rf /tmp/pgvector \
 && apt-get purge -y --auto-remove git build-essential \
 && rm -rf /var/lib/apt/lists/*

USER 1001
