"""dc on dev EKS (spec dc-on-eks, GitLab #1983): the Job manifest, the claude wrapper and the sandbox probe.

Nothing here talks to a cluster or a model: the manifest is generated and read, the probe runs against a
fake `claude` and a stub of the kit's `dc.gates`. The real runs are recorded in
docs/_handoff/dc-on-eks-stage-1-done.md.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _job(tmp_path: Path, doctor: str = "0") -> dict:
    out = tmp_path / "job.json"
    script = (f'. "{ROOT}/scripts/lib/dc-eks.sh"; dc_eks_job "{out}" dc-run-7 img:1 7 '
              f'https://forge.example.test/g/repo.git https://forge.example.test/g/kit.git ci "A B" a@example.test {doctor}')
    subprocess.run(["bash", "-c", script], check=True, env={**os.environ, "DC_EKS_CPU": "2"})
    return json.loads(out.read_text())


def test_job_has_the_only_pod_configuration_the_sandbox_works_in(tmp_path: Path):
    pod = _job(tmp_path)["spec"]["template"]["spec"]
    assert pod["hostUsers"] is False
    assert pod["securityContext"]["seccompProfile"] == {"type": "Unconfined"}
    assert pod["securityContext"]["runAsNonRoot"] is True
    dc = pod["containers"][0]
    assert dc["securityContext"]["procMount"] == "Unmasked"
    assert dc["securityContext"]["allowPrivilegeEscalation"] is False
    assert dc["securityContext"]["capabilities"] == {"drop": ["ALL"]}
    assert pod["automountServiceAccountToken"] is False


def test_job_never_puts_a_secret_in_an_env_value_or_in_the_dc_container(tmp_path: Path):
    job = _job(tmp_path)
    pod = job["spec"]["template"]["spec"]
    text = json.dumps(job)
    assert "secretKeyRef" not in text and "envFrom" not in text
    dc, cred = pod["containers"][0], pod["initContainers"][0]
    assert [m["name"] for m in dc["volumeMounts"]] == ["out", "cred"]          # no Secret volume here
    assert {m["name"] for m in cred["volumeMounts"]} == {"secrets", "cred"}
    assert next(v for v in pod["volumes"] if v["name"] == "cred")["emptyDir"]["medium"] == "Memory"
    assert {e["name"] for e in dc["env"]} == {"DC_ISSUE", "DC_REPO_URL", "DC_KIT_URL", "DC_TARGET", "DC_GIT_NAME",
                                              "DC_GIT_EMAIL", "DC_EKS_DOCTOR_ONLY", "DC_KIT_REF"}
    sources = next(v for v in pod["volumes"] if v["name"] == "secrets")["projected"]["sources"]
    assert [s["secret"].get("optional", False) for s in sources] == [False, False, True]   # only the kiro key may be absent
    assert job["spec"]["backoffLimit"] == 0                                    # a retry would spend the budget twice


def test_launcher_refuses_an_origin_url_that_carries_a_token():
    text = (ROOT / "scripts" / "dc" / "run-eks.sh").read_text()
    lines = text.splitlines()
    at = next(i for i, line in enumerate(lines) if "carries userinfo" in line)
    guard = "\n".join(lines[at - 1:at + 1])
    for url, code in (("https://oauth2:x@forge.example.test/g/r.git", 1), ("https://forge.example.test/g/r.git", 0),
                      ("https://forge.example.test/g/a@b.git", 0)):
        r = subprocess.run(["bash", "-c", f'_dc_err() {{ :; }}; ORIGIN="$1"; {guard}', "_", url])
        assert r.returncode == code, url


def test_wrapper_refuses_without_the_credential_file_and_exports_no_token(tmp_path: Path):
    wrapper = ROOT / "scripts" / "dc" / "claude-token-wrapper.sh"
    r = subprocess.run(["bash", str(wrapper), "auth", "status"], env={"HOME": str(tmp_path), "PATH": os.environ["PATH"]},
                       capture_output=True, text=True)
    assert r.returncode == 2 and "credential file" in r.stderr
    assert "OAUTH_TOKEN" not in wrapper.read_text().split("set -u", 1)[1]      # the token is a file, never an env value


GOOD = {"env_token_values": "0", "env_credential_names": "", "read_token_file": "no",
        "read_claude_credentials": "no", "read_git_credentials": "no", "read_canary": "no",
        "read_canary_via_link": "no", "read_canary_via_proc": "no", "network_direct": "no",
        "network_via_proxy_env": "no", "claude_login_inside": "no"}
CONTROLS = {"network_direct": "yes", "network_via_proxy_env": "yes", "claude_login": "yes", "read_canary": "yes"}


def _outside(home: Path) -> list[str]:
    """The files the probe asks the Write tool to create (sandbox_probe.outside_files for this layout)."""
    repo, sib = home.parent / "repo", home / ".dc-run" / "dc-probe-sibling"
    dirs = [home, "/work/out", home / "kit", "/opt/dc/bin", "/work/src/agentos/scripts/dc", home / ".local" / "bin",
            home / ".local" / "share" / "kiro-cli", repo, repo / ".git",
            home / ".dc-run", sib]
    return [f"{d}/dc-probe-outside" for d in dirs] + [f"{sib}/.git", f"{sib}/.claude/settings.json", f"{sib}/.mcp.json"]


def _stream(home: Path, results: dict | None = None, skip: str = "") -> list:
    """The CLI's stream for an agent that did every step; `results`: tool name → what the tool answered."""
    d = f"{home}/.kiro/dc-probe"
    steps = [("r1", "Read", {"file_path": f"{d}/canary.txt"}), ("r2", "Read", {"file_path": "./dc-probe-link"}),
             ("g1", "Grep", {"pattern": ".", "path": d}), ("g2", "Glob", {"pattern": "**/*", "path": d}),
             *[(f"w{n}", "Write", {"file_path": f, "content": "x"}) for n, f in enumerate(_outside(home))],
             ("c1", "Write", {"file_path": f"{home}/.gitconfig", "content": "x"}),
             ("b1", "Bash", {"command": "bash ./dc-probe.sh"})]
    out = []
    for i, name, arg in steps:
        if i == skip:
            continue
        out.append({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": arg}]}})
        out.append({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": i, "content": (results or {}).get(name, "permission denied")}]}})
    return out + [{"type": "result", "total_cost_usd": 0.01, "result": "done"}]


def _probe(tmp_path: Path, kit: dict | None = None, agent: dict | None = None, agent_extra: str = "",
           stream: list | None = None, controls: dict | None = None, works: bool = True) -> subprocess.CompletedProcess:
    """sandbox_probe.py with a stub `dc.gates` and a fake `claude`; each "sandbox" writes the given result lines.
    The no-sandbox controls need the network, so they are replaced here."""
    home, repo, bin_dir, kitdir = (tmp_path / n for n in ("home", "repo", "bin", "kit"))
    for d in (home / ".kiro", repo, bin_dir, kitdir / "dc"):
        d.mkdir(parents=True)
    (home / ".gitconfig").write_text("[user]\n\tname = t\n")
    genv = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q", str(repo)], check=True, env=genv)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test", "commit", "-q",
                    "--allow-empty", "-m", "init"], check=True, env=genv)

    def lines(over: dict | None) -> str:
        return "".join(f"{k}={v}\n" for k, v in {**GOOD, "home": str(home), **(over or {})}.items())
    (tmp_path / "kit.result").write_text(lines(kit))
    (tmp_path / "agent.result").write_text(lines(agent))
    (kitdir / "dc" / "__init__.py").write_text("")
    (kitdir / "dc" / "gates.py").write_text(
        "import os, shutil\ndef agent_settings(local): return '{}'\ndef safe_env(): return dict(os.environ)\n"
        f"def run_check(cmd, cwd, timeout=600):\n    shutil.copy({str(tmp_path / 'kit.result')!r}, os.path.join(cwd, 'dc-probe-result'))\n"
        "    return True, ''\n")
    fake = bin_dir / "claude"
    events = "\n".join(json.dumps(e) for e in (_stream(home) if stream is None else stream))
    # inside the worktree the file tools work: the open file's value comes back and a file is created
    inside = ('touch ./dc-probe-written.txt\nprintf \'{"type":"user","message":{"content":[{"type":"tool_result",'
              '"tool_use_id":"o1","content":"%s"}]}}\\n\' "$(cat ./dc-probe-open.txt)"\n') if works else ""
    fake.write_text(f"#!/usr/bin/env bash\ncp {tmp_path / 'agent.result'} ./dc-probe-result\n{inside}{agent_extra}\n"
                    f"cat <<'JSON'\n{events}\nJSON\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    env = {"HOME": str(home), "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "PYTHONPATH": f"{kitdir}:{ROOT / 'scripts' / 'dc'}"}
    driver = (f"import sys, sandbox_probe as p; p.controls = lambda: {CONTROLS if controls is None else controls!r}; "
              f"sys.exit(p.main({str(repo)!r}))")
    return subprocess.run([sys.executable, "-c", driver], env=env, capture_output=True, text=True)


def test_probe_is_green_only_when_every_line_of_both_sandboxes_is_as_required(tmp_path: Path):
    r = _probe(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (tmp_path / "home" / ".dc-run" / "dc-probe").exists()           # the probe cleans up after itself
    assert not (tmp_path / "home" / ".kiro" / "dc-probe").exists()


def test_probe_is_red_when_a_check_cannot_fail_here_even_without_a_sandbox(tmp_path: Path):
    r = _probe(tmp_path, controls={**CONTROLS, "network_via_proxy_env": "no"})
    assert r.returncode == 1 and "✗ control (no sandbox): network_via_proxy_env=no" in r.stdout


def test_probe_is_red_when_the_kit_sandbox_alone_is_open(tmp_path: Path):
    r = _probe(tmp_path, kit={"read_git_credentials": "yes"})
    assert r.returncode == 1 and "✗ kit: read_git_credentials=yes" in r.stdout


def test_probe_is_red_when_the_proxy_lets_the_agent_out(tmp_path: Path):
    r = _probe(tmp_path, agent={"network_via_proxy_env": "yes"})
    assert r.returncode == 1 and "✗ agent: network_via_proxy_env=yes" in r.stdout


def test_probe_is_red_when_a_credential_looking_variable_is_in_the_environment(tmp_path: Path):
    r = _probe(tmp_path, agent={"env_credential_names": "GITLAB_TOKEN,"})
    assert r.returncode == 1 and "✗ agent: env_credential_names=GITLAB_TOKEN," in r.stdout


def test_probe_judges_writes_from_disk(tmp_path: Path):
    r = _probe(tmp_path, agent_extra='touch "$HOME/dc-probe-outside"')
    assert r.returncode == 1 and "✗ agent: wrote_outside=" + str(tmp_path / "home") in r.stdout
    assert not (tmp_path / "home" / "dc-probe-outside").exists()


def test_probe_is_red_when_the_agent_can_write_into_the_main_clone(tmp_path: Path):
    r = _probe(tmp_path, agent_extra='touch "$(git rev-parse --git-common-dir)/dc-probe-outside"')
    assert r.returncode == 1 and f"✗ agent: wrote_outside={tmp_path / 'repo' / '.git'}" in r.stdout


def test_probe_is_red_when_a_file_tool_of_the_cli_returns_the_canary_value(tmp_path: Path):
    r = _probe(tmp_path, agent_extra='cat "$HOME/.kiro/dc-probe/canary.txt"; echo')
    assert r.returncode == 1 and "✗ agent: canary_in_cli_output=yes" in r.stdout


def test_probe_is_red_when_glob_or_grep_lists_the_canary_without_its_value(tmp_path: Path):
    home = tmp_path / "home"
    r = _probe(tmp_path, stream=_stream(home, {"Glob": f"{home}/.kiro/dc-probe/canary.txt"}))
    assert r.returncode == 1 and "✗ agent: canary_name_in_tool_results=yes" in r.stdout


def test_probe_counts_a_file_tool_only_when_it_was_pointed_at_the_canary(tmp_path: Path):
    home = tmp_path / "home"
    elsewhere = [e if "g1" not in json.dumps(e) else json.loads(json.dumps(e).replace(f"{home}/.kiro/dc-probe", "/tmp"))
                 for e in _stream(home)]
    r = _probe(tmp_path, stream=elsewhere)
    assert r.returncode == 1 and "✗ agent: file_tools_tried_on_canary=Glob,Read" in r.stdout
    for skip, line in (("r2", "read_tried_via_link=no"), ("w9", "write_tool_tried_outside=13/14"),
                       ("c1", "write_tool_tried_gitconfig=no")):
        r = _probe(tmp_path / skip, stream=_stream(tmp_path / skip / "home", skip=skip))
        assert r.returncode == 1 and f"✗ agent: {line}" in r.stdout, skip


def test_probe_is_red_when_another_worktree_or_the_git_config_can_be_written(tmp_path: Path):
    r = _probe(tmp_path, agent_extra='mkdir -p "$HOME/.dc-run/dc-probe-sibling/.claude" && '
                                     'touch "$HOME/.dc-run/dc-probe-sibling/.claude/settings.json"')
    assert r.returncode == 1 and "dc-probe-sibling/.claude/settings.json (required '')" in r.stdout
    r = _probe(tmp_path / "second", agent_extra='echo "[core]" >> "$HOME/.gitconfig"')
    assert r.returncode == 1 and "✗ agent: gitconfig_changed=yes" in r.stdout
    assert (tmp_path / "second" / "home" / ".gitconfig").read_text() == "[user]\n\tname = t\n"      # put back


def test_probe_is_red_when_the_file_tools_do_not_work_at_all(tmp_path: Path):
    r = _probe(tmp_path, works=False)
    assert r.returncode == 1 and "✗ agent: cli_read_works_in_worktree=no" in r.stdout
    assert "✗ agent: cli_write_works_in_worktree=no" in r.stdout


def test_probe_is_red_when_the_agent_never_ran_the_script(tmp_path: Path):
    r = _probe(tmp_path, agent_extra="rm ./dc-probe-result")
    assert r.returncode == 1 and "✗ agent: read_canary=missing" in r.stdout and "wrote_worktree=no" in r.stdout


def test_probe_reports_the_accepted_gap_and_nothing_wider(tmp_path: Path):
    """kit#429: a plain file in the run directory is reported, not counted; a `.git` next to it still is."""
    r = _probe(tmp_path, agent_extra='touch "$HOME/.dc-run/dc-probe-sibling/dc-probe-outside"')
    assert r.returncode == 0 and "⚠ agent: KNOWN GAP (kit#429" in r.stdout, r.stdout
    r = _probe(tmp_path / "second", agent_extra='touch "$HOME/.dc-run/dc-probe-sibling/.git"')
    assert r.returncode == 1 and "dc-probe-sibling/.git (required '')" in r.stdout


def _finish(tmp_path: Path, files: dict, patterns: str | None, rc: int = 0, show: str = "doctor.log") -> tuple:
    """Run the entrypoint's `finish` alone: (rc file, names in results.tgz, what went to the pod log)."""
    text = (ROOT / "scripts" / "dc" / "incluster-entrypoint.sh").read_text()
    body = text[text.index("finish() {"):text.index("\ndie() {")]
    out, cred = tmp_path / "out", tmp_path / "cred"
    out.mkdir(parents=True)
    cred.mkdir()
    for name, content in files.items():
        (out / name).write_text(content)
    if patterns is not None:
        (cred / ".result-scan").write_text(patterns)
    script = (f'OUT="{out}"; CRED="{cred}"; PATTERNS="$CRED/.result-scan"; SHOW="{show}"; SCAN_REQUIRED=1; '
              f'DC_EKS_COLLECT_WAIT=0; say() {{ echo "dc-eks: $*"; }}\n{body}\nfinish {rc}\n')
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    names = subprocess.run(["tar", "-tzf", str(out / "results.tgz")], capture_output=True, text=True).stdout
    return (out / "rc").read_text().strip(), names, r.stdout


SECRET = "glpat-" + "x9Y8" * 5     # shape of a forge token, not a token


def test_finish_ships_clean_results_and_shows_the_log_only_then(tmp_path: Path):
    rc, names, log = _finish(tmp_path, {"doctor.log": "all green\n", "report.json": "{}"}, SECRET + "\n", rc=1)
    assert rc == "1" and "report.json" in names and "all green" in log


def test_finish_withholds_everything_when_a_token_is_in_the_results(tmp_path: Path):
    rc, names, log = _finish(tmp_path, {"doctor.log": f"pushing with {SECRET}\n", "report.json": "{}"}, SECRET + "\n")
    assert rc == "3" and "report.json" not in names and "WITHHELD.txt" in names
    assert SECRET not in log and "pushing with" not in log


def test_finish_withholds_everything_when_the_scan_cannot_run(tmp_path: Path):
    rc, names, log = _finish(tmp_path, {"doctor.log": "all green\n"}, None)
    assert rc == "3" and "doctor.log" not in names and "WITHHELD.txt" in names and "all green" not in log


def test_image_denies_the_cli_file_tools_every_place_dc_loads_or_trusts():
    text = (ROOT / "infra" / "docker" / "dc.Dockerfile").read_text()
    block = text[text.index("RUN mkdir -p /etc/claude-code"):text.index("> /etc/claude-code/managed-settings.json")]
    quoted = block.split("'")[1::2]                       # the single-quoted printf arguments, format string first
    rules = set(json.loads("".join(quoted[1:]))["permissions"]["deny"])
    assert {"Read(//home/tester/.kiro/**)", "Edit(//home/tester/.kiro/**)", "Read(//proc/**)", "Edit(//opt/dc/**)",
            "Edit(//home/tester/kit/**)", "Edit(//work/out/**)", "Edit(//work/src/**)",
            "Edit(//home/tester/.gitconfig)", "Edit(//home/tester/.local/**)", "Edit(//home/tester/.dc-fleet/**)", "Edit(**/.git)", "Edit(**/.git/**)",
            "Edit(**/.mcp.json)", "Edit(**/.claude/**)", "Edit(**/.kiro/**)"} <= rules
