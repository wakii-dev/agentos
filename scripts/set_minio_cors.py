#!/usr/bin/env python3
"""Set CORS on agentos-artifacts bucket for browser access.

NOTE: Some MinIO versions return `NotImplemented` for PutBucketCors. The
authoritative CORS config for our cluster is on the **ingress nginx**
(see infra/helm/agentos-api/templates/minio-ingress.yaml — annotations
nginx.ingress.kubernetes.io/cors-*). This script is a best-effort
secondary that adds bucket-level CORS where the MinIO server supports it.
Failure here is not fatal.

Hosts are **v3's** (AD-2). They used to be `s3.agentops.test` / `agentops.test`,
which belong to AgentOps **v2** — a different cluster that owns port 80 on a
developer machine, so this script silently configured the wrong object store
(and ADR-0069 forbids a v3 default carrying the name `agentops`). The endpoint
carries `:8080` because `infra/kind/cluster.yaml` maps the ingress HTTP port to
hostPort 8080, and the origin carries `:8443` for the same reason — both match
`AGENTOS_S3_EXTERNAL_URL` / `AGENTOS_CORS_ALLOWED_ORIGINS` in
`infra/helm/agentos-*/values-local.yaml`. This is a kind-local helper; a
non-kind target is configured through the ingress annotations, not here.
"""
import sys

import boto3
from botocore.exceptions import ClientError

s3 = boto3.client(
    "s3",
    endpoint_url="http://s3.agentos.test:8080",
    aws_access_key_id="minioadmin",
    aws_secret_access_key="minioadmin12345",
    region_name="us-east-1",
)

try:
    s3.put_bucket_cors(
        Bucket="agentos-artifacts",
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": ["https://agentos.test:8443"],
                    "AllowedMethods": ["GET", "HEAD"],
                    "AllowedHeaders": ["*"],
                    "ExposeHeaders": ["Content-Length", "Content-Range", "ETag"],
                    "MaxAgeSeconds": 3600,
                }
            ]
        },
    )
    print("CORS set on agentos-artifacts bucket (MinIO bucket-level).")
except ClientError as exc:
    code = exc.response.get("Error", {}).get("Code", "")
    if code == "NotImplemented":
        print(
            "MinIO version does not support PutBucketCors. "
            "Relying on ingress-nginx CORS annotations instead — OK.",
            file=sys.stderr,
        )
    else:
        print(f"PutBucketCors failed: {exc}", file=sys.stderr)
        sys.exit(1)
