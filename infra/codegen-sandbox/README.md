# Code-gen execution sandbox (gVisor) — enablement guide

Implements R-08 of `docs/specs/agent-fidelity-capture-execute-verify.html`.

LLM-authored Python (`agent_spec.code_gen.custom_python`) is the escape hatch for
logic the parameterized operation vocabulary can't express. Executing it is a
remote-code-execution surface on a cluster holding **finance data + PII + multiple
tenants**, so it is **execution-gated** and ships **OFF**.

## Current state: DISABLED (fail-closed)

`settings.codegen_sandbox_enabled = False` (default). The interpreter routes every
code-gen request to `RejectingSandbox`, which raises `CodeGenNotApproved`. No
generated Python executes anywhere. The 6 first-class operation kinds
(merge/transform/reconcile/detect/report/fetch) cover the main execution path and
need **no** sandbox.

## What must pass before enabling

Do **not** set `AGENTOPS_CODEGEN_SANDBOX_ENABLED=true` until ALL of:

1. **gVisor on a node pool** — `runsc` + `containerd-shim-runsc-v1` installed,
   containerd handler `runsc` configured, nodes labelled `sandbox.gke.io/runtime=gvisor`.
   Apply `runtimeclass-gvisor.yaml`. (kind nodes need a custom image — gVisor is
   not shipped by default.)
2. **NetworkPolicy enforced** — a CNI that enforces policy (Calico/Cilium), then
   apply `networkpolicy-deny-all.yaml`. Verify egress is actually blocked (the
   default kind CNI does **not** enforce NetworkPolicy).
3. **Runner image** — `agentops-codegen-runner` built with a minimal harness that
   reads code+inputs from the mounted volume, executes, writes the result; no
   secrets, no service-account token (`automountServiceAccountToken: false`).
4. **Security pen-test** — adversarial review of: gVisor escape attempts, egress
   bypass, resource-exhaustion, the harness's input/output handling, and that a
   failed run is final (`backoffLimit: 0`). Document the result in the spec
   Reviewer Log before flipping the flag.
5. **Tenant isolation** — one Job per run, inputs scoped to the run's tenant,
   audit per principal; no cross-tenant data on the work volume.

## Isolation guarantees (encoded in `build_gvisor_job_manifest`)

| Control | Mechanism |
|---|---|
| Syscall isolation | `runtimeClassName: gvisor` (runsc user-space kernel) |
| No network | deny-all NetworkPolicy (no egress/DNS/DB/internet) |
| Read-only FS | `readOnlyRootFilesystem: true` + ephemeral `/work`, `/tmp` only |
| Non-root | `runAsNonRoot`, `runAsUser: 65534`, `drop: [ALL]` caps |
| No privilege escalation | `allowPrivilegeEscalation: false` |
| Resource bound | CPU/memory limits + `activeDeadlineSeconds` wall-clock |
| No credentials | `automountServiceAccountToken: false`, no env secrets |
| No retries | `backoffLimit: 0` — a failed/timed-out run is final |

## Config surface (`services/api/config.py`, `AGENTOPS_*` env)

- `codegen_sandbox_enabled` (default `false`)
- `codegen_sandbox_runtime_class` (`gvisor`)
- `codegen_sandbox_namespace` (`ho-agentops`)
- `codegen_sandbox_image` (`agentops-codegen-runner:dev`)
- `codegen_sandbox_timeout_s` (`120`), `_cpu_limit` (`1`), `_mem_limit` (`512Mi`)
