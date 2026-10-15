"""Cluster client layer for the code-gen sandbox (skill-fidelity R-08).

Split out of ``sandbox.py`` to keep that module under the 500-LOC guardrail.
Provides two interchangeable async clients used by ``GvisorJobSandbox`` to
submit/poll/log/delete the one-shot gVisor Job:

- :class:`_KubectlClient` — shells out to the ``kubectl`` CLI (no extra dep).
- :class:`_PyK8sClient`  — the kubernetes python client, if installed + authed.

:func:`load_k8s_client` picks the python client first, falls back to kubectl,
and FAILS CLOSED (raises :class:`SandboxError`) if neither is usable so the
sandbox never silently no-ops into a false success.

All object I/O is JSON; nothing is interpolated into a shell. Blocking python
client calls are offloaded with ``asyncio.to_thread`` to honour the async API.
"""

from __future__ import annotations

import asyncio
import json
from typing import Protocol

from services.runtime.specs.sandbox import SandboxError


class ClusterClient(Protocol):
    async def apply(self, manifest: dict, namespace: str) -> None: ...
    async def job_phase(self, name: str, namespace: str) -> str: ...
    async def pod_logs(self, name: str, namespace: str) -> str: ...
    async def delete_job(self, name: str, namespace: str) -> None: ...
    async def delete_config_map(self, name: str, namespace: str) -> None: ...


class _KubectlClient:
    """Cluster client over the ``kubectl`` CLI (no python kubernetes dep).

    Each call shells out to ``kubectl`` and runs it off the event loop. All
    object I/O is JSON/stdin so nothing is interpolated into a shell. Used when
    the kubernetes python client isn't installed but ``kubectl`` is on PATH.
    """

    def __init__(self, kubectl: str = "kubectl") -> None:
        self._kubectl = kubectl

    async def _run(self, args: list[str], *, stdin: str | None = None) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            self._kubectl, *args,
            stdin=asyncio.subprocess.PIPE if stdin is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await proc.communicate(stdin.encode("utf-8") if stdin is not None else None)
        return proc.returncode or 0, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")

    async def apply(self, manifest: dict, namespace: str) -> None:
        rc, _out, err = await self._run(
            ["apply", "-n", namespace, "-f", "-"], stdin=json.dumps(manifest)
        )
        if rc != 0:
            raise SandboxError(f"kubectl apply failed: {err.strip()[:300]}")

    async def job_phase(self, name: str, namespace: str) -> str:
        rc, out, _err = await self._run(
            ["get", "job", name, "-n", namespace, "-o", "json"]
        )
        if rc != 0:
            return "Pending"  # not yet visible / transient — keep polling
        try:
            status = json.loads(out).get("status", {})
        except ValueError:
            return "Pending"
        for cond in status.get("conditions", []):
            if cond.get("type") == "Complete" and cond.get("status") == "True":
                return "Complete"
            if cond.get("type") == "Failed" and cond.get("status") == "True":
                return "Failed"
        return "Pending"

    async def pod_logs(self, name: str, namespace: str) -> str:
        # Logs by job label; tolerate a not-yet-ready pod (empty logs).
        rc, out, _err = await self._run(
            ["logs", "-n", namespace, f"job/{name}", "--tail=-1"]
        )
        return out if rc == 0 else ""

    async def delete_job(self, name: str, namespace: str) -> None:
        await self._run(
            ["delete", "job", name, "-n", namespace, "--ignore-not-found", "--wait=false"]
        )

    async def delete_config_map(self, name: str, namespace: str) -> None:
        await self._run(
            ["delete", "configmap", name, "-n", namespace, "--ignore-not-found", "--wait=false"]
        )


class _PyK8sClient:
    """Cluster client over the kubernetes python client, if installed.

    Blocking client calls are offloaded with ``asyncio.to_thread`` so the async
    contract holds. Only used when ``import kubernetes`` succeeds AND in-cluster
    or kubeconfig auth loads; otherwise the factory falls back to kubectl.
    """

    def __init__(self, batch, core) -> None:
        self._batch = batch
        self._core = core
        from kubernetes.client.rest import ApiException  # type: ignore

        self._ApiException = ApiException

    @classmethod
    def try_load(cls) -> "_PyK8sClient | None":
        try:
            from kubernetes import client, config  # type: ignore
        except Exception:  # noqa: BLE001 — not installed → caller falls back
            return None
        try:
            try:
                config.load_incluster_config()
            except Exception:  # noqa: BLE001 — not in-cluster, try local kubeconfig
                config.load_kube_config()
        except Exception:  # noqa: BLE001 — no usable auth → caller falls back
            return None
        return cls(client.BatchV1Api(), client.CoreV1Api())

    async def apply(self, manifest: dict, namespace: str) -> None:
        kind = manifest.get("kind")
        try:
            if kind == "Job":
                await asyncio.to_thread(self._batch.create_namespaced_job, namespace, manifest)
            elif kind == "ConfigMap":
                await asyncio.to_thread(self._core.create_namespaced_config_map, namespace, manifest)
            else:  # pragma: no cover — only Job/ConfigMap are ever applied
                raise SandboxError(f"unsupported manifest kind: {kind}")
        except self._ApiException as exc:  # type: ignore[misc]
            raise SandboxError(f"k8s create {kind} failed: {exc.status} {exc.reason}") from exc

    async def job_phase(self, name: str, namespace: str) -> str:
        try:
            job = await asyncio.to_thread(self._batch.read_namespaced_job_status, name, namespace)
        except self._ApiException:  # type: ignore[misc]
            return "Pending"
        for cond in (job.status.conditions or []):
            if cond.type == "Complete" and cond.status == "True":
                return "Complete"
            if cond.type == "Failed" and cond.status == "True":
                return "Failed"
        return "Pending"

    async def pod_logs(self, name: str, namespace: str) -> str:
        try:
            pods = await asyncio.to_thread(
                self._core.list_namespaced_pod, namespace, label_selector=f"job-name={name}"
            )
            if not pods.items:
                return ""
            pod_name = pods.items[0].metadata.name
            return await asyncio.to_thread(
                self._core.read_namespaced_pod_log, pod_name, namespace
            ) or ""
        except self._ApiException:  # type: ignore[misc]
            return ""

    async def delete_job(self, name: str, namespace: str) -> None:
        try:
            await asyncio.to_thread(
                self._batch.delete_namespaced_job, name, namespace,
                propagation_policy="Background",
            )
        except self._ApiException:  # type: ignore[misc]
            pass

    async def delete_config_map(self, name: str, namespace: str) -> None:
        try:
            await asyncio.to_thread(self._core.delete_namespaced_config_map, name, namespace)
        except self._ApiException:  # type: ignore[misc]
            pass


def load_k8s_client() -> ClusterClient:
    """Pick a cluster client: kubernetes python client > kubectl CLI.

    Fail-closed: if NEITHER a usable python client NOR a ``kubectl`` binary is
    available, raise :class:`SandboxError` (never silently no-op into a false
    success). This is what makes the unit env — no client, no cluster — return a
    clean failure instead of hanging or pretending to run.
    """
    py = _PyK8sClient.try_load()
    if py is not None:
        return py
    import shutil

    if shutil.which("kubectl"):
        return _KubectlClient()
    raise SandboxError(
        "no kubernetes access: neither the kubernetes python client (with usable "
        "auth) nor a kubectl binary is available — refusing to run code-gen"
    )
