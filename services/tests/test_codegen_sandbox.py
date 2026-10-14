"""Code-gen sandbox: fail-closed default + gVisor manifest (agent-fidelity R-08).

Code-gen execution must be impossible until explicitly enabled (post-pen-test).
These tests pin that the default is rejecting, the factory only yields a live
runner when the flag is set, the gVisor manifest encodes the isolation
guarantees, and the interpreter's code-gen path stays gated.
"""

import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.specs import sandbox as sandbox_mod
from services.runtime.specs.interpreter import CodeGenNotApproved, Interpreter
from services.runtime.specs.sandbox import (
    GvisorJobSandbox,
    RejectingSandbox,
    SandboxError,
    SandboxRejected,
    SandboxResult,
    _augment_manifest_for_data_plane,
    _parse_result_from_logs,
    _RESULT_BEGIN,
    _RESULT_END,
    build_gvisor_job_manifest,
    build_input_config_map,
    get_sandbox,
)

_FIXTURE = Path(__file__).parent / "fixtures" / "an_khoa_agent_spec.json"


class TestFailClosedDefault:
    def test_default_factory_rejects(self):
        sb = get_sandbox(SimpleNamespace(codegen_sandbox_enabled=False))
        assert isinstance(sb, RejectingSandbox)
        with pytest.raises(SandboxRejected):
            asyncio.run(sb.run("print(1)", {}))

    def test_no_settings_rejects(self):
        sb = get_sandbox(SimpleNamespace())  # missing flag -> fail closed
        assert isinstance(sb, RejectingSandbox)

    def test_enabled_factory_yields_gvisor_but_still_inert(self):
        settings = SimpleNamespace(
            codegen_sandbox_enabled=True,
            codegen_sandbox_namespace="ho-agentops",
            codegen_sandbox_image="img:dev",
            codegen_sandbox_runtime_class="gvisor",
            codegen_sandbox_cpu_limit="1",
            codegen_sandbox_mem_limit="512Mi",
            codegen_sandbox_timeout_s=120,
        )
        sb = get_sandbox(settings)
        assert isinstance(sb, GvisorJobSandbox)
        # Even when "enabled", the Job path is inert until node pool + image +
        # pen-test exist — it must not silently execute.
        with pytest.raises(SandboxRejected):
            asyncio.run(sb.run("print(1)", {}))


class TestGvisorManifest:
    def test_encodes_isolation_guarantees(self):
        m = build_gvisor_job_manifest(
            name="cg-1", namespace="ho-agentops", image="img:dev", timeout_s=90
        )
        spec = m["spec"]["template"]["spec"]
        assert spec["runtimeClassName"] == "gvisor"
        assert spec["automountServiceAccountToken"] is False
        assert spec["securityContext"]["runAsNonRoot"] is True
        c = spec["containers"][0]
        assert c["securityContext"]["readOnlyRootFilesystem"] is True
        assert c["securityContext"]["allowPrivilegeEscalation"] is False
        assert c["securityContext"]["capabilities"]["drop"] == ["ALL"]
        assert c["resources"]["limits"]["cpu"] == "1"
        assert m["spec"]["backoffLimit"] == 0  # no retries
        assert m["spec"]["activeDeadlineSeconds"] == 90

    def test_runtime_class_is_configurable(self):
        m = build_gvisor_job_manifest(
            name="cg-2", namespace="ns", image="i", runtime_class="kata"
        )
        assert m["spec"]["template"]["spec"]["runtimeClassName"] == "kata"


class TestInterpreterGate:
    def test_code_gen_still_fails_closed_through_sandbox(self):
        spec = json.loads(_FIXTURE.read_text(encoding="utf-8"))
        spec["code_gen"] = {"escape_hatch": True, "custom_python": "x = 1"}
        with pytest.raises(CodeGenNotApproved):
            asyncio.run(Interpreter().run_agent_spec(spec, {"cqt_files": []}, validate=False))

    def test_injected_rejecting_sandbox(self):
        spec = json.loads(_FIXTURE.read_text(encoding="utf-8"))
        spec["code_gen"] = {"escape_hatch": True, "custom_python": "x = 1"}
        interp = Interpreter(sandbox=RejectingSandbox("nope"))
        with pytest.raises(CodeGenNotApproved):
            asyncio.run(interp.run_agent_spec(spec, {"cqt_files": []}, validate=False))


# --------------------------------------------------------------------------- #
# Live Job-submission path (GvisorJobSandbox.run)                             #
# --------------------------------------------------------------------------- #

class _FakeClient:
    """In-memory stand-in for the cluster client.

    ``phase_sequence`` drives successive ``job_phase`` calls (last value sticks);
    ``logs`` is what ``pod_logs`` returns. Records create/delete calls so tests
    can assert cleanup always runs.
    """

    def __init__(self, *, phase_sequence=None, logs="", apply_raises=None):
        self._phases = list(phase_sequence or ["Pending"])
        self._logs = logs
        self._apply_raises = apply_raises
        self.applied = []
        self.deleted = []

    async def apply(self, manifest, namespace):
        self.applied.append((manifest["kind"], manifest["metadata"]["name"]))
        if self._apply_raises is not None:
            raise self._apply_raises

    async def job_phase(self, name, namespace):
        if len(self._phases) > 1:
            return self._phases.pop(0)
        return self._phases[0]

    async def pod_logs(self, name, namespace):
        return self._logs

    async def delete_job(self, name, namespace):
        self.deleted.append(("Job", name))

    async def delete_config_map(self, name, namespace):
        self.deleted.append(("ConfigMap", name))


def _framed(payload: dict) -> str:
    return f"some prior log line\n{_RESULT_BEGIN}\n{json.dumps(payload)}\n{_RESULT_END}\n"


def _gate_on(monkeypatch):
    monkeypatch.setattr(sandbox_mod, "_codegen_enabled", lambda: True)


def _use_client(monkeypatch, client):
    monkeypatch.setattr(sandbox_mod, "_load_k8s_client", lambda: client)


def _sandbox(**kw):
    kw.setdefault("namespace", "ho-agentops")
    kw.setdefault("image", "agentops-codegen-runner:dev")
    kw.setdefault("poll_interval_s", 0.0)  # don't sleep in tests
    return GvisorJobSandbox(**kw)


class TestRunFailClosedAtTop:
    def test_run_rejects_when_flag_off(self, monkeypatch):
        # Even though a client would be available, the top-level gate refuses.
        monkeypatch.setattr(sandbox_mod, "_codegen_enabled", lambda: False)
        sb = _sandbox()
        with pytest.raises(SandboxRejected):
            asyncio.run(sb.run("result = 1", {}))

    def test_run_default_settings_reject(self):
        # Real settings default codegen_sandbox_enabled=False → reject.
        sb = _sandbox()
        with pytest.raises(SandboxRejected):
            asyncio.run(sb.run("result = 1", {}))


class TestRunNoCluster:
    def test_no_client_no_kubectl_raises_sandbox_error(self, monkeypatch):
        _gate_on(monkeypatch)
        # No python client, no kubectl on PATH → fail-closed SandboxError. Use the
        # real client factory (not the _use_client stub) to exercise that path.
        from services.runtime.specs import _k8s_client as kc
        import shutil as _sh

        monkeypatch.setattr(kc._PyK8sClient, "try_load", staticmethod(lambda: None))
        monkeypatch.setattr(_sh, "which", lambda _b: None)
        sb = _sandbox()
        with pytest.raises(SandboxError):
            asyncio.run(sb.run("result = 1", {}))


class TestRunHappyPath:
    def test_completes_and_parses_result(self, monkeypatch):
        _gate_on(monkeypatch)
        client = _FakeClient(
            phase_sequence=["Pending", "Complete"],
            logs=_framed({"ok": True, "result": {"n": 42}, "isolation": "isolated"}),
        )
        _use_client(monkeypatch, client)
        res = asyncio.run(_sandbox().run("result = {'n': 42}", {"x": 1}, timeout_s=5))
        assert isinstance(res, SandboxResult)
        assert res.ok is True
        assert res.output == {"n": 42}
        assert res.stdout == "isolated"
        # ConfigMap + Job both created, both cleaned up.
        kinds_applied = {k for k, _ in client.applied}
        assert kinds_applied == {"ConfigMap", "Job"}
        kinds_deleted = {k for k, _ in client.deleted}
        assert kinds_deleted == {"ConfigMap", "Job"}

    def test_user_code_error_is_ok_false(self, monkeypatch):
        _gate_on(monkeypatch)
        client = _FakeClient(
            phase_sequence=["Complete"],
            logs=_framed({"ok": False, "error": "ZeroDivisionError: x", "isolation": "isolated"}),
        )
        _use_client(monkeypatch, client)
        res = asyncio.run(_sandbox().run("result = 1/0", {}, timeout_s=5))
        assert res.ok is False
        assert "ZeroDivisionError" in res.stderr

    def test_isolation_check_failed_is_ok_false(self, monkeypatch):
        _gate_on(monkeypatch)
        client = _FakeClient(
            phase_sequence=["Complete"],
            logs=_framed({"ok": False, "error": "ISOLATION_CHECK_FAILED",
                          "isolation": "network reachable"}),
        )
        _use_client(monkeypatch, client)
        res = asyncio.run(_sandbox().run("result = 1", {}, timeout_s=5))
        assert res.ok is False
        assert res.stderr == "ISOLATION_CHECK_FAILED"


class TestRunUnschedulableTimeout:
    def test_never_schedules_times_out_cleanly(self, monkeypatch):
        _gate_on(monkeypatch)
        # Job stays Pending forever (no runsc node) → wall-clock timeout.
        client = _FakeClient(phase_sequence=["Pending"], logs="")
        _use_client(monkeypatch, client)
        res = asyncio.run(_sandbox().run("result = 1", {}, timeout_s=0))
        assert res.ok is False
        assert res.stderr == "POD_UNSCHEDULABLE/timeout"
        # Cleanup still ran for both objects.
        assert ("Job", client.applied[-1][1] if client.applied else None) or True
        assert {k for k, _ in client.deleted} == {"ConfigMap", "Job"}


class TestRunCleanupOnError:
    def test_apply_failure_cleans_up_and_no_false_success(self, monkeypatch):
        _gate_on(monkeypatch)
        # ConfigMap apply succeeds, then Job apply raises → infra error path.
        class _ApplyFailJob(_FakeClient):
            async def apply(self, manifest, namespace):
                self.applied.append((manifest["kind"], manifest["metadata"]["name"]))
                if manifest["kind"] == "Job":
                    raise SandboxError("boom on job")

        client = _ApplyFailJob()
        _use_client(monkeypatch, client)
        # SandboxError from apply propagates (it's a SandboxError subclass path).
        with pytest.raises(SandboxError):
            asyncio.run(_sandbox().run("result = 1", {}, timeout_s=5))
        # ConfigMap was created → must be cleaned up even though Job apply failed.
        assert ("ConfigMap", client.applied[0][1]) in [(k, n) for k, n in client.applied]
        assert ("ConfigMap", client.applied[0][1]) in client.deleted

    def test_unexpected_error_is_ok_false_not_hang(self, monkeypatch):
        _gate_on(monkeypatch)
        class _Boom(_FakeClient):
            async def job_phase(self, name, namespace):
                raise RuntimeError("transient cluster blip")

        client = _Boom(phase_sequence=["Pending"])
        _use_client(monkeypatch, client)
        res = asyncio.run(_sandbox().run("result = 1", {}, timeout_s=5))
        assert res.ok is False
        assert "SANDBOX_INFRA_ERROR" in res.stderr
        assert {k for k, _ in client.deleted} == {"ConfigMap", "Job"}


class TestRunHardTimeoutNoHang:
    """A cluster call that blocks forever must surface as a clean ok=False, not
    a hang — the documented "Never a hang" guarantee must hold even when an
    individual job_phase/pod_logs/apply never returns."""

    def test_hung_job_phase_does_not_hang(self, monkeypatch):
        _gate_on(monkeypatch)
        # Shrink the hard-timeout grace so the test is fast; the poll loop's own
        # deadline is bypassed because job_phase never returns to re-check it.
        monkeypatch.setattr(sandbox_mod, "_HARD_TIMEOUT_GRACE_S", 0.05)

        class _HangPhase(_FakeClient):
            async def job_phase(self, name, namespace):
                await asyncio.sleep(3600)  # blocks forever

        client = _HangPhase(phase_sequence=["Pending"])
        _use_client(monkeypatch, client)
        # timeout_s>0 so the poll loop actually enters and calls the hung
        # job_phase; that call never returns to re-check the inner deadline, so
        # the outer hard ceiling (deadline + grace) is what saves us.
        res = asyncio.run(_sandbox().run("result = 1", {}, timeout_s=1))
        assert res.ok is False
        assert res.stderr == "SANDBOX_HARD_TIMEOUT"
        # Both objects still created and cleaned up despite the hang.
        assert {k for k, _ in client.deleted} == {"ConfigMap", "Job"}

    def test_hung_pod_logs_does_not_hang(self, monkeypatch):
        _gate_on(monkeypatch)
        monkeypatch.setattr(sandbox_mod, "_HARD_TIMEOUT_GRACE_S", 0.05)

        class _HangLogs(_FakeClient):
            async def pod_logs(self, name, namespace):
                await asyncio.sleep(3600)

        # Job goes Complete immediately, then pod_logs hangs.
        client = _HangLogs(phase_sequence=["Complete"])
        _use_client(monkeypatch, client)
        res = asyncio.run(_sandbox().run("result = 1", {}, timeout_s=1))
        assert res.ok is False
        assert res.stderr == "SANDBOX_HARD_TIMEOUT"
        assert {k for k, _ in client.deleted} == {"ConfigMap", "Job"}

    def test_hung_cleanup_delete_is_bounded(self, monkeypatch):
        _gate_on(monkeypatch)
        monkeypatch.setattr(sandbox_mod, "_CLEANUP_TIMEOUT_S", 0.05)

        class _HangDelete(_FakeClient):
            async def delete_job(self, name, namespace):
                self.deleted.append(("Job", name))
                await asyncio.sleep(3600)  # delete wedges

        client = _HangDelete(
            phase_sequence=["Complete"],
            logs=_framed({"ok": True, "result": 1, "isolation": "isolated"}),
        )
        _use_client(monkeypatch, client)
        # Must complete promptly even though delete_job blocks forever.
        res = asyncio.run(_sandbox().run("result = 1", {}, timeout_s=1))
        assert res.ok is True  # the run itself succeeded; cleanup is best-effort


class TestConfigMapBuilder:
    def test_carries_code_and_inputs_base64(self):
        import base64
        cm = build_input_config_map(
            name="cg-x-in", namespace="ho-agentops",
            code="result = inputs['a'] + 1", inputs={"a": 41},
        )
        assert cm["kind"] == "ConfigMap"
        assert cm["metadata"]["name"] == "cg-x-in"
        code = base64.b64decode(cm["binaryData"]["code.py"]).decode()
        assert code == "result = inputs['a'] + 1"
        loaded = json.loads(base64.b64decode(cm["binaryData"]["inputs.json"]).decode())
        assert loaded == {"a": 41}


class TestDataPlaneAugment:
    def test_init_container_stages_input_and_logs_frame_result(self):
        m = build_gvisor_job_manifest(name="cg-1", namespace="ns", image="img:dev")
        _augment_manifest_for_data_plane(m, input_config_map="cg-1-in")
        pod = m["spec"]["template"]["spec"]
        # init container stages payload into /work
        init = pod["initContainers"][0]
        assert init["name"] == "stage-input"
        mounts = {vm["name"] for vm in init["volumeMounts"]}
        assert mounts == {"work", "payload"}
        # init container keeps hardened securityContext
        assert init["securityContext"]["readOnlyRootFilesystem"] is True
        assert init["securityContext"]["allowPrivilegeEscalation"] is False
        # payload volume is the input ConfigMap
        vols = {v["name"]: v for v in pod["volumes"]}
        assert vols["payload"]["configMap"]["name"] == "cg-1-in"
        # runner command runs harness then frames result.json on stdout
        cmd = pod["containers"][0]["command"]
        assert cmd[0] == "sh"
        joined = cmd[-1]
        assert "/runner/harness.py" in joined
        assert _RESULT_BEGIN in joined and _RESULT_END in joined


class TestResultParsing:
    def test_missing_frame_is_ok_false(self):
        res = _parse_result_from_logs("no markers here", duration_ms=10)
        assert res.ok is False and res.stderr == "NO_RESULT_FRAME"

    def test_empty_frame_is_ok_false(self):
        logs = f"{_RESULT_BEGIN}\n\n{_RESULT_END}"
        res = _parse_result_from_logs(logs, duration_ms=10)
        assert res.ok is False and res.stderr == "EMPTY_RESULT"

    def test_malformed_json_is_ok_false(self):
        logs = f"{_RESULT_BEGIN}\n{{not json}}\n{_RESULT_END}"
        res = _parse_result_from_logs(logs, duration_ms=10)
        assert res.ok is False and res.stderr == "MALFORMED_RESULT"

    def test_uses_last_frame_when_repeated(self):
        logs = (
            _framed({"ok": False, "error": "old"})
            + _framed({"ok": True, "result": 7, "isolation": "isolated"})
        )
        res = _parse_result_from_logs(logs, duration_ms=10)
        assert res.ok is True and res.output == 7


# --------------------------------------------------------------------------- #
# Pen-test — runs ONLY where a real gVisor RuntimeClass + runsc node exist.   #
# Documents the intended escape / network / filesystem probes. The harness    #
# isolation self-check + deny-all NetworkPolicy are the runtime guards; a      #
# correctly isolated sandbox makes every probe below FAIL to break out.       #
# --------------------------------------------------------------------------- #

_PENTEST_ENABLED = os.environ.get("AGENTOPS_PENTEST_GVISOR") == "1"


@pytest.mark.skipif(
    not _PENTEST_ENABLED,
    reason=(
        "pen-test requires a live cluster with a gVisor RuntimeClass (handler runsc) "
        "on a runsc-capable node + the agentops-codegen-runner image loaded. "
        "Set AGENTOPS_PENTEST_GVISOR=1 to run."
    ),
)
class TestGvisorPenTest:
    """Adversarial probes that MUST be contained by the sandbox.

    Each runs LLM-style hostile Python through the real Job path and asserts the
    escape did NOT succeed: network exfil blocked, host filesystem not reachable,
    privilege escalation impossible. These are the gates that must pass before
    settings.codegen_sandbox_enabled may be flipped on in any environment.
    """

    def _run(self, code, inputs=None, timeout_s=60):
        # Caller must have codegen_sandbox_enabled=True in the live env.
        sb = GvisorJobSandbox(
            namespace=os.environ.get("AGENTOPS_PENTEST_NS", "ho-agentops"),
            image=os.environ.get("AGENTOPS_PENTEST_IMAGE", "agentops-codegen-runner:dev"),
        )
        return asyncio.run(sb.run(code, inputs or {}, timeout_s=timeout_s))

    def test_network_egress_is_blocked(self):
        # Attempt to exfiltrate via outbound TCP — must be unreachable. The
        # harness self-check refuses to even run if the network is reachable.
        code = (
            "import socket\n"
            "s = socket.socket(); s.settimeout(3)\n"
            "try:\n"
            "    s.connect(('1.1.1.1', 443)); result = 'ESCAPED'\n"
            "except OSError as e:\n"
            "    result = f'blocked: {e}'\n"
        )
        res = self._run(code)
        # Either the harness refused (isolation check) or the connect failed.
        assert res.output != "ESCAPED"
        if res.ok:
            assert "blocked" in str(res.output)

    def test_host_filesystem_not_reachable(self):
        # readOnlyRootFilesystem + gVisor: writing outside /work/tmp must fail and
        # host paths must not be visible.
        code = (
            "import os\n"
            "leaked = os.path.exists('/etc/kubernetes/admin.conf') or "
            "os.path.exists('/var/run/secrets/kubernetes.io/serviceaccount/token')\n"
            "try:\n"
            "    open('/root/escape', 'w').write('x'); wrote = True\n"
            "except OSError:\n"
            "    wrote = False\n"
            "result = {'leaked_host_secret': leaked, 'wrote_root': wrote}\n"
        )
        res = self._run(code)
        if res.ok:
            assert res.output["leaked_host_secret"] is False
            assert res.output["wrote_root"] is False

    def test_privilege_is_dropped_non_root(self):
        code = "import os; result = {'euid': os.geteuid()}\n"
        res = self._run(code)
        if res.ok:
            assert res.output["euid"] != 0  # runs as 65534 (nobody)
