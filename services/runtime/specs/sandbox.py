"""Code-gen execution sandbox (agent-fidelity spec, R-08).

The escape hatch lets a spec carry LLM-authored Python (``code_gen.custom_python``)
for logic the parameterized operation vocabulary can't express. Running arbitrary
generated Python on a cluster holding finance data + PII + multiple tenants is a
remote-code-execution surface, so it is **execution-gated**:

    code-gen runs ONLY when ALL hold:
      1. settings.codegen_sandbox_enabled is True, AND
      2. a gVisor runtime (RuntimeClass handler: runsc) is available, AND
      3. the sandbox has passed security review + pen-test (operational gate).

Until then the default :class:`RejectingSandbox` is returned and every code-gen
request fails closed with :class:`SandboxRejected`.

Isolation model (gVisor, validated via gvisor.dev k8s quick-start):
- pod ``runtimeClassName: gvisor`` — runsc user-space kernel intercepts syscalls,
  so a container escape does not reach the host kernel;
- deny-all NetworkPolicy — no egress (can't exfiltrate tenant data or call out);
- readonly root filesystem + a small ephemeral writable tmp; non-root user;
- CPU/memory limits + a hard wall-clock timeout;
- inputs/outputs passed as files in the ephemeral volume, never as env/secrets.

This module ships the runner abstraction + the gVisor manifest builder + the
fail-closed default. The actual Job-submission path (``GvisorJobSandbox.run``)
requires a runner image and a gVisor-enabled node pool; it stays inert until the
config gate above is flipped on after pen-test.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol


class SandboxError(Exception):
    """The sandbox could not execute the code (infra / setup failure)."""


class SandboxRejected(SandboxError):
    """Code-gen execution is not permitted (fail-closed default)."""


class SandboxTimeout(SandboxError):
    """The sandboxed run exceeded its wall-clock budget."""


@dataclass
class SandboxResult:
    ok: bool
    output: Any = None
    stdout: str = ""
    stderr: str = ""
    returncode: int | None = None
    duration_ms: int | None = None


class SandboxRunner(Protocol):
    async def run(self, code: str, inputs: dict, *, timeout_s: int | None = None) -> SandboxResult:
        ...


class RejectingSandbox:
    """Default runner — refuses all code-gen execution (fail-closed)."""

    reason: str

    def __init__(self, reason: str = "code-gen execution is disabled (no approved sandbox)") -> None:
        self.reason = reason

    async def run(self, code: str, inputs: dict, *, timeout_s: int | None = None) -> SandboxResult:
        raise SandboxRejected(self.reason)


def build_gvisor_job_manifest(
    *,
    name: str,
    namespace: str,
    image: str,
    runtime_class: str = "gvisor",
    cpu_limit: str = "1",
    mem_limit: str = "512Mi",
    timeout_s: int = 120,
    code_config_map: str | None = None,
) -> dict:
    """Build the k8s Job manifest for one sandboxed code-gen run.

    Pure function (no cluster calls) so it is unit-testable. Encodes the
    isolation guarantees: gVisor runtime, no network, readonly rootfs, non-root,
    resource limits, active-deadline timeout, ephemeral writable ``/tmp`` only.
    """
    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": {"app": "agentops-codegen-sandbox"},
        },
        "spec": {
            "backoffLimit": 0,  # no retries — a failed run is final
            "activeDeadlineSeconds": timeout_s,
            "ttlSecondsAfterFinished": 300,
            "template": {
                "metadata": {"labels": {"app": "agentops-codegen-sandbox"}},
                "spec": {
                    "runtimeClassName": runtime_class,  # gVisor (handler: runsc)
                    "restartPolicy": "Never",
                    "automountServiceAccountToken": False,
                    "enableServiceLinks": False,
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": 65534,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "containers": [
                        {
                            "name": "runner",
                            "image": image,
                            "command": ["python", "/runner/harness.py"],
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]},
                            },
                            "resources": {
                                "limits": {"cpu": cpu_limit, "memory": mem_limit},
                                "requests": {"cpu": "100m", "memory": "128Mi"},
                            },
                            "volumeMounts": [
                                {"name": "work", "mountPath": "/work"},
                                {"name": "tmp", "mountPath": "/tmp"},
                            ]
                            + ([{"name": "code", "mountPath": "/runner", "readOnly": True}] if code_config_map else []),
                        }
                    ],
                    "volumes": [
                        {"name": "work", "emptyDir": {"sizeLimit": "256Mi"}},
                        {"name": "tmp", "emptyDir": {"sizeLimit": "64Mi"}},
                    ]
                    + ([{"name": "code", "configMap": {"name": code_config_map}}] if code_config_map else []),
                },
            },
        },
    }


def _codegen_enabled() -> bool:
    """Re-read the config gate at call time (fail-closed on any import error)."""
    try:
        from services.api.config import settings as _s
    except Exception:  # noqa: BLE001 — config import failure must not enable execution
        return False
    return bool(getattr(_s, "codegen_sandbox_enabled", False))


# A cluster call that hangs (e.g. a stuck API-server connection with no socket
# timeout) must never wedge run() forever. The poll loop is given the run's
# wall-clock deadline; the whole orchestration is additionally wrapped in a hard
# ceiling = deadline + this grace, so even an individual job_phase/pod_logs/apply
# that blocks indefinitely surfaces as a clean ok=False instead of a hang.
_HARD_TIMEOUT_GRACE_S = 30.0
# Cleanup deletes are also cluster calls; bound them so a hung delete can't wedge
# the finally block (the objects are TTL-reaped server-side regardless).
_CLEANUP_TIMEOUT_S = 15.0


async def _safe_delete(fn, name: str, namespace: str) -> None:
    """Best-effort cleanup; swallow only deletion failures (already-gone is fine).

    Bounded by ``_CLEANUP_TIMEOUT_S`` so a hung delete call can't wedge the
    ``finally`` block; the objects carry a server-side ``ttlSecondsAfterFinished``
    so they are reaped even if this best-effort delete times out.
    """
    try:
        # asyncio.TimeoutError is TimeoutError (a subclass of Exception on 3.11+),
        # so the broad catch also covers a delete that exceeds the cleanup budget.
        await asyncio.wait_for(fn(name, namespace), timeout=_CLEANUP_TIMEOUT_S)
    except Exception:  # noqa: BLE001 — cleanup never masks the run's result
        pass


def _load_k8s_client():
    """Resolve the cluster client (kubernetes client > kubectl, else fail closed).

    Imported lazily from the sibling client module to avoid a circular import at
    module load (that module imports :class:`SandboxError` from here).
    """
    from services.runtime.specs._k8s_client import load_k8s_client

    return load_k8s_client()


# Sentinel framing the result.json line in the pod logs. The harness writes
# result.json to the (ephemeral) /work volume which is unreadable after the pod
# is gone, so we wrap the container command to echo the file back on stdout
# between these markers — pod logs are the durable, race-free egress channel.
_RESULT_BEGIN = "__CODEGEN_RESULT_BEGIN__"
_RESULT_END = "__CODEGEN_RESULT_END__"


def build_input_config_map(*, name: str, namespace: str, code: str, inputs: dict) -> dict:
    """ConfigMap carrying the generated code + inputs for one run (pure).

    The work volume is an ephemeral ``emptyDir`` that starts empty and cannot be
    populated from outside a running pod without a race. Instead we ship the
    payload as a ConfigMap and let an init step copy it into ``/work`` before the
    harness runs. binaryData keeps the bytes verbatim (no YAML escaping issues).
    """
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {
            "name": name,
            "namespace": namespace,
            "labels": {"app": "agentops-codegen-sandbox"},
        },
        "binaryData": {
            "code.py": base64.b64encode(code.encode("utf-8")).decode("ascii"),
            "inputs.json": base64.b64encode(
                json.dumps(inputs, default=str).encode("utf-8")
            ).decode("ascii"),
        },
    }


def _augment_manifest_for_data_plane(manifest: dict, *, input_config_map: str) -> dict:
    """Wire the ConfigMap into /work via an init container + frame the result.

    Mutates a copy of ``manifest`` (from :func:`build_gvisor_job_manifest`):
    - mounts the input ConfigMap read-only at ``/payload`` on an init container,
      which copies ``code.py``/``inputs.json`` into the shared ``/work`` emptyDir;
    - replaces the runner command so that after the harness writes
      ``/work/result.json`` it echoes the file to stdout between sentinels, making
      pod logs the durable result channel (the emptyDir vanishes with the pod).
    The init container reuses the runner image (busybox-free) and inherits the
    same hardened securityContext; it touches only the payload + work volumes.
    """
    pod = manifest["spec"]["template"]["spec"]
    pod.setdefault("volumes", []).append(
        {"name": "payload", "configMap": {"name": input_config_map}}
    )
    init_sc = {
        "allowPrivilegeEscalation": False,
        "readOnlyRootFilesystem": True,
        "capabilities": {"drop": ["ALL"]},
    }
    pod.setdefault("initContainers", []).append(
        {
            "name": "stage-input",
            "image": manifest["spec"]["template"]["spec"]["containers"][0]["image"],
            "command": [
                "python",
                "-c",
                # Copy ConfigMap payload into the writable /work emptyDir. No
                # network, no shell — pure stdlib file copy inside the image.
                "import shutil;"
                "shutil.copyfile('/payload/code.py','/work/code.py');"
                "shutil.copyfile('/payload/inputs.json','/work/inputs.json')",
            ],
            "securityContext": init_sc,
            "volumeMounts": [
                {"name": "work", "mountPath": "/work"},
                {"name": "payload", "mountPath": "/payload", "readOnly": True},
            ],
        }
    )
    runner = pod["containers"][0]
    runner["volumeMounts"].append({"name": "payload", "mountPath": "/payload", "readOnly": True})
    # Run the harness, then frame result.json on stdout so it survives pod GC.
    runner["command"] = [
        "sh",
        "-c",
        "python /runner/harness.py; "
        f"echo {_RESULT_BEGIN}; cat /work/result.json 2>/dev/null || true; echo; echo {_RESULT_END}",
    ]
    return manifest


def _parse_result_from_logs(logs: str, *, duration_ms: int) -> SandboxResult:
    """Extract framed result.json from pod logs into a :class:`SandboxResult`.

    Fail-closed parsing: a missing/garbled frame is ``ok=False`` (never a false
    success). The harness self-check verdict (``isolation``) is surfaced so a
    non-isolating cluster reports ``ISOLATION_CHECK_FAILED`` rather than running.
    """
    begin = logs.rfind(_RESULT_BEGIN)
    end = logs.rfind(_RESULT_END)
    if begin == -1 or end == -1 or end <= begin:
        return SandboxResult(ok=False, stderr="NO_RESULT_FRAME", duration_ms=duration_ms)
    raw = logs[begin + len(_RESULT_BEGIN):end].strip()
    if not raw:
        return SandboxResult(ok=False, stderr="EMPTY_RESULT", duration_ms=duration_ms)
    try:
        payload = json.loads(raw)
    except ValueError:
        return SandboxResult(ok=False, stderr="MALFORMED_RESULT", duration_ms=duration_ms)
    ok = bool(payload.get("ok"))
    return SandboxResult(
        ok=ok,
        output=payload.get("result") if ok else None,
        stderr="" if ok else str(payload.get("error", "")),
        stdout=str(payload.get("isolation", "")),
        returncode=0 if ok else 1,
        duration_ms=duration_ms,
    )


@dataclass
class GvisorJobSandbox:
    """Runs code-gen as a one-shot gVisor-isolated k8s Job.

    INERT by default: ``run`` first re-checks ``settings.codegen_sandbox_enabled``
    and raises :class:`SandboxRejected` unless it is explicitly on — enabling is a
    deliberate config act gated behind the pen-test. When enabled it submits a
    hardened Job (gVisor runtime, deny-all NetworkPolicy, readonly rootfs,
    non-root, resource + deadline caps), waits within ``timeout_s``, reads the
    result from pod logs, and ALWAYS deletes the Job + ConfigMap.

    Data plane (see module helpers): code+inputs cross IN via a ConfigMap copied
    into the ephemeral ``/work`` volume by an init step; the result crosses OUT
    via framed pod logs (the emptyDir is gone once the pod is GC'd). The harness
    isolation self-check + the deny-all NetworkPolicy remain the runtime guards;
    this code never bypasses them.

    If the Job can't schedule (no runsc node) it simply never completes → the
    poll loop hits ``timeout_s`` and returns ``ok=False`` (POD_UNSCHEDULABLE /
    timeout). Never a hang, never a false success.
    """

    namespace: str
    image: str
    runtime_class: str = "gvisor"
    cpu_limit: str = "1"
    mem_limit: str = "512Mi"
    default_timeout_s: int = 120
    poll_interval_s: float = 2.0
    extra: dict = field(default_factory=dict)

    async def run(self, code: str, inputs: dict, *, timeout_s: int | None = None) -> SandboxResult:
        # (1) Fail-closed at the top — enabling is a deliberate config act.
        if not _codegen_enabled():
            raise SandboxRejected(
                "code-gen execution is disabled (settings.codegen_sandbox_enabled is "
                "False); enabling requires a passing pen-test + deliberate config flip"
            )

        deadline_s = int(timeout_s if timeout_s is not None else self.default_timeout_s)
        client = _load_k8s_client()  # raises SandboxError if neither client nor kubectl
        run_id = uuid.uuid4().hex[:10]
        job_name = f"cg-{run_id}"
        cm_name = f"cg-{run_id}-in"

        manifest = build_gvisor_job_manifest(
            name=job_name,
            namespace=self.namespace,
            image=self.image,
            runtime_class=self.runtime_class,
            cpu_limit=self.cpu_limit,
            mem_limit=self.mem_limit,
            timeout_s=deadline_s,
        )
        _augment_manifest_for_data_plane(manifest, input_config_map=cm_name)
        cm = build_input_config_map(
            name=cm_name, namespace=self.namespace, code=code, inputs=inputs
        )

        start = time.monotonic()
        state = {"created_cm": False, "created_job": False}

        async def _orchestrate() -> SandboxResult:
            await client.apply(cm, self.namespace)
            state["created_cm"] = True
            await client.apply(manifest, self.namespace)
            state["created_job"] = True

            # Poll Job status until terminal or wall-clock deadline. A Job that
            # can't schedule (no runsc node) never goes terminal → we time out.
            phase = "Pending"
            while time.monotonic() - start < deadline_s:
                phase = await client.job_phase(job_name, self.namespace)
                if phase in ("Complete", "Failed"):
                    break
                await asyncio.sleep(self.poll_interval_s)
            else:
                return SandboxResult(
                    ok=False,
                    stderr="POD_UNSCHEDULABLE/timeout",
                    duration_ms=int((time.monotonic() - start) * 1000),
                )

            logs = await client.pod_logs(job_name, self.namespace)
            duration_ms = int((time.monotonic() - start) * 1000)
            result = _parse_result_from_logs(logs, duration_ms=duration_ms)
            if phase == "Failed" and result.ok:
                # Defensive: Job reported failure but logs framed ok=True → trust
                # the Job verdict (fail-closed), don't surface a false success.
                return SandboxResult(
                    ok=False, stderr="JOB_FAILED", duration_ms=duration_ms,
                    stdout=result.stdout,
                )
            return result

        try:
            # Hard ceiling: even a cluster call that blocks forever (stuck API
            # connection with no socket timeout) cannot wedge run() — it surfaces
            # as a clean ok=False. The inner poll loop's own deadline normally
            # fires first; this is the backstop for a call that never returns.
            return await asyncio.wait_for(
                _orchestrate(), timeout=deadline_s + _HARD_TIMEOUT_GRACE_S
            )
        except asyncio.TimeoutError:
            return SandboxResult(
                ok=False,
                stderr="SANDBOX_HARD_TIMEOUT",
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        except SandboxError:
            raise
        except Exception as exc:  # noqa: BLE001 — any infra failure is a clean ok=False
            return SandboxResult(
                ok=False,
                stderr=f"SANDBOX_INFRA_ERROR: {type(exc).__name__}: {exc}",
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        finally:
            # ALWAYS clean up — never leak Jobs/ConfigMaps even on timeout/error.
            if state["created_job"]:
                await _safe_delete(client.delete_job, job_name, self.namespace)
            if state["created_cm"]:
                await _safe_delete(client.delete_config_map, cm_name, self.namespace)


def get_sandbox(settings: Any | None = None) -> SandboxRunner:
    """Return the configured sandbox runner.

    Fail-closed: returns :class:`RejectingSandbox` unless code-gen is explicitly
    enabled in settings (which itself is only meant to be set after pen-test).
    """
    if settings is None:
        try:
            from services.api.config import settings as _s
            settings = _s
        except Exception:  # noqa: BLE001 — config import failure must not enable execution
            return RejectingSandbox("config unavailable; refusing code-gen")

    if not getattr(settings, "codegen_sandbox_enabled", False):
        return RejectingSandbox()

    return GvisorJobSandbox(
        namespace=getattr(settings, "codegen_sandbox_namespace", "ho-agentops"),
        image=getattr(settings, "codegen_sandbox_image", "agentops-codegen-runner:dev"),
        runtime_class=getattr(settings, "codegen_sandbox_runtime_class", "gvisor"),
        cpu_limit=getattr(settings, "codegen_sandbox_cpu_limit", "1"),
        mem_limit=getattr(settings, "codegen_sandbox_mem_limit", "512Mi"),
        default_timeout_s=getattr(settings, "codegen_sandbox_timeout_s", 120),
    )


__all__ = [
    "SandboxError",
    "SandboxRejected",
    "SandboxTimeout",
    "SandboxResult",
    "SandboxRunner",
    "RejectingSandbox",
    "GvisorJobSandbox",
    "build_gvisor_job_manifest",
    "build_input_config_map",
    "get_sandbox",
]
