# Fine-tuned Model IP Protection

> WS 3.3 — Intellectual Property protection for fine-tuned model weights.

## 1. Storage & Encryption

- **Location**: S3/MinIO bucket `fpt-agentops-models-{env}` (per environment)
- **Encryption**: AES-256 at rest via separate KMS key per model
  - Key alias: `alias/agentops-model-{use_case}-{version}`
  - Key rotation: annual (automated via KMS policy)
- **Bucket policy**: deny all public access; VPC endpoint only

## 2. Access Control

| Role | Access | Justification |
|------|--------|---------------|
| AgentOps Engineer (D) | Read + Deploy | Deployment operations |
| ML Engineer | Read + Write | Training pipeline output |
| Platform Admin | Full | Key rotation, emergency |
| External partners | NONE | Models are FPT proprietary IP |

- IAM policy: `fpt-agentops-model-access-{role}`
- MFA required for write operations
- All access logged to CloudTrail / audit_log table

## 3. Integrity & Signing

- Every model release includes:
  - SHA-256 checksum of weights file(s)
  - GPG signature by ML Engineer (key in `docs/governance/signing-keys.md`)
  - Version tag in model registry
- Deployment pipeline verifies checksum before loading weights
- Tamper detection: checksum mismatch → alert + block deployment

## 4. License Terms

- Fine-tuned weights are **FPT Retail proprietary**
- Base model license (Llama 3.1): Meta Community License — derivative works allowed for commercial use
- Fine-tuned weights NOT to be:
  - Shared with external parties without legal approval
  - Published to public model hubs (HuggingFace, etc.)
  - Used outside FPT Retail business operations
- Training data: redacted per `services/runtime/ai/redactor.py` — no customer PII in weights

## 5. Model Registry

| Field | Description |
|-------|-------------|
| `model_id` | `{use_case}-{base_model}-{version}` |
| `base_model` | e.g. `meta-llama/Llama-3.1-8B-Instruct` |
| `training_date` | ISO 8601 timestamp |
| `dataset_hash` | SHA-256 of training JSONL |
| `checksum` | SHA-256 of final weights |
| `lora_config` | LoRA hyperparameters used |
| `eval_metrics` | accuracy, cost, latency from eval framework |
| `status` | `training` / `evaluating` / `staged` / `deployed` / `retired` |

## 6. IP Register Entry

See `docs/governance/ip-register.md` for the master register.

| Asset | Type | Owner | Classification |
|-------|------|-------|----------------|
| Tax Invoice Extraction Model (UC-1) | Fine-tuned weights | FPT Retail AI | Confidential |
| Bank Categorization Model (UC-2) | Fine-tuned weights | FPT Retail AI | Confidential |
| Training pipeline code | Source code | FPT Retail AI | Internal |
| Evaluation framework | Source code | FPT Retail AI | Internal |

## 7. Incident Response

If model weights are suspected leaked:
1. Revoke KMS key immediately (renders stored weights unreadable)
2. Rotate to new model version
3. Audit access logs for unauthorized downloads
4. Notify Legal + CISO within 4 hours
5. Post-incident: root cause analysis + access policy tightening
