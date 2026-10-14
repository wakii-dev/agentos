#!/usr/bin/env python3
"""Set CORS on agentops-artifacts bucket for browser access.

NOTE: Some MinIO versions return `NotImplemented` for PutBucketCors. The
authoritative CORS config for our cluster is on the **ingress nginx**
(see infra/helm/agentops-api/templates/minio-ingress.yaml — annotations
nginx.ingress.kubernetes.io/cors-*). This script is a best-effort
secondary that adds bucket-level CORS where the MinIO server supports it.
Failure here is not fatal.
"""
import sys

import boto3
from botocore.exceptions import ClientError

s3 = boto3.client(
    "s3",
    endpoint_url="http://s3.agentops.test",
    aws_access_key_id="minioadmin",
    aws_secret_access_key="minioadmin12345",
    region_name="us-east-1",
)

try:
    s3.put_bucket_cors(
        Bucket="agentops-artifacts",
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": ["http://agentops.test", "https://agentops.test"],
                    "AllowedMethods": ["GET", "HEAD"],
                    "AllowedHeaders": ["*"],
                    "ExposeHeaders": ["Content-Length", "Content-Range", "ETag"],
                    "MaxAgeSeconds": 3600,
                }
            ]
        },
    )
    print("CORS set on agentops-artifacts bucket (MinIO bucket-level).")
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
