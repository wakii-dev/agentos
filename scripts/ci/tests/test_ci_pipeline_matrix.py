"""#2671 R-3: which pipeline GitLab creates, and which jobs it holds, for each way a pipeline starts.

Evaluates `workflow:rules` and every job's `rules` (extends resolved) of .gitlab-ci.yml + its prod CD include
against a small set of pipeline contexts. It is the executable form of the table in the handoff
docs/_handoff/2671-r3-done.md and of the header comment of .gitlab-ci.yml.

The evaluator knows only what this file uses: `$VAR`, strings, `==`, `!=`, `=~ /re/`, `&&`, `||`, parentheses and
bare `$VAR`. A rule with `changes:` counts as matching (an upper bound: the real pipeline holds the same jobs or fewer).
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
RESERVED = {"workflow", "stages", "variables", "default", "include"}
MR = {"CI_PIPELINE_SOURCE": "merge_request_event", "CI_MERGE_REQUEST_IID": "7", "CI_COMMIT_REF_PROTECTED": "false",
      "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "ci"}  # an MR INTO `ci`: the only one that creates a pipeline (B 2026-12-03)
MR_TO_MAIN = {**MR, "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": "main", "CI_MERGE_REQUEST_SOURCE_BRANCH_NAME": "ci"}
BRANCH = {"CI_COMMIT_BRANCH": "feat/1-x", "CI_COMMIT_REF_PROTECTED": "false"}
RUN_CI = {"RUN_CI": "true"}
OPEN_MR = {"CI_OPEN_MERGE_REQUESTS": "frt/agentos!7"}
POST_MERGE_JOBS = {"close-merged-issues", "deploy-eks"}
AUTO_DEPLOY_JOBS = {"auto-deploy-plan", "auto-deploy-run"}  # #2679: the whole pipeline of the 10-minute schedule on `ci`
AUTO_DEPLOY = {"CI_PIPELINE_SOURCE": "schedule", "AUTO_DEPLOY_EKS": "true", "CI_COMMIT_BRANCH": "ci", "CI_COMMIT_REF_PROTECTED": "true"}


def load_ci(text: str | None = None, include: str | None = None) -> dict:
    ci = yaml.safe_load(text if text is not None else (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8"))
    extra = include if include is not None else (ROOT / ".gitlab" / "ci" / "prod-cd.yml").read_text(encoding="utf-8")
    return {**yaml.safe_load(extra), **ci}


def evaluate(expression: str, env: dict[str, str]) -> bool:
    def value(name: str) -> str | None:
        return env.get(name) or None  # unset and empty are both null for GitLab's `==`, and falsy as a bare variable

    def match(subject: str | None, pattern: str) -> bool:
        return subject is not None and re.search(pattern, subject) is not None

    python = re.sub(r"(\$\w+)\s*=~\s*/((?:\\.|[^/])+)/", r'_m(\1, r"\2")', expression)
    python = python.replace("&&", " and ").replace("||", " or ")
    python = re.sub(r"\$(\w+)", r'_v("\1")', python)
    return bool(eval(python, {"__builtins__": {}}, {"_v": value, "_m": match}))  # noqa: S307 — the repository's own rules


def first_rule(rules: list[dict], env: dict[str, str]) -> dict | None:
    for rule in rules:
        if "if" in rule and not evaluate(rule["if"], env):
            continue
        return rule
    return None


def resolve(ci: dict, name: str) -> dict:
    job = ci[name]
    parents = job.get("extends") or []
    merged: dict = {}
    for parent in [parents] if isinstance(parents, str) else parents:
        merged.update(resolve(ci, parent))
    merged.update(job)
    return merged


def pipeline_jobs(ci: dict, context: dict[str, str]) -> set[str] | None:
    """The jobs of the pipeline created for `context`, or None when GitLab creates no pipeline."""
    env = {"CI_DEFAULT_BRANCH": "main", **context}
    rule = first_rule(ci["workflow"]["rules"], env)
    if rule is None or rule.get("when") == "never":
        return None
    env.update(rule.get("variables", {}))
    jobs: set[str] = set()
    for name, body in ci.items():
        if name.startswith(".") or name in RESERVED or not isinstance(body, dict):
            continue
        job = resolve(ci, name)
        if "script" not in job and "trigger" not in job:  # a trigger job (auto-deploy-run, #2679) is a job too
            continue
        chosen = first_rule(job["rules"], env) if "rules" in job else {}
        if chosen is not None and chosen.get("when") != "never":
            jobs.add(name)
    return jobs


@pytest.fixture(scope="module")
def ci() -> dict:
    return load_ci()


@pytest.fixture(scope="module")
def run_ci_jobs(ci: dict) -> set[str]:
    jobs = pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "push", **BRANCH, **RUN_CI})  # a branch pipeline, no source-scoped job
    assert jobs
    return jobs


# ── a plain merge request ────────────────────────────────────────────────────────────────────────────

def test_a_plain_merge_request_pipeline_holds_only_be_tests_mr(ci: dict) -> None:
    assert pipeline_jobs(ci, MR) == {"be-tests-mr"}


def test_a_merge_request_into_main_creates_no_pipeline(ci: dict) -> None:
    # the release MR ci -> main, or any MR into main: the `main` flow is exactly what it was before R-3
    assert pipeline_jobs(ci, MR_TO_MAIN) is None
    assert pipeline_jobs(ci, {**MR_TO_MAIN, "CI_MERGE_REQUEST_SOURCE_BRANCH_NAME": "feat/1-x"}) is None
    for target in ("main", "release/1", "feat/2-y", ""):
        assert pipeline_jobs(ci, {**MR, "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": target}) is None, target


def test_an_opted_in_merge_request_into_main_holds_the_opt_in_set_and_never_be_tests_mr(ci: dict, run_ci_jobs: set[str]) -> None:
    assert pipeline_jobs(ci, {**MR_TO_MAIN, **RUN_CI}) == run_ci_jobs  # as before R-3: RUN_CI alone decides


def test_no_other_job_starts_on_an_mr_event_alone(ci: dict) -> None:
    # the four jobs that carried a dead `merge_request_event` rule must wait for RUN_CI again
    for name in ("bff-checks", "rust-checks", "contracts-check", "error-contract-check"):
        assert name not in pipeline_jobs(ci, MR)
        assert name in pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "web", **BRANCH, **RUN_CI}), name


def test_an_mr_pipeline_that_is_also_opted_in_adds_be_tests_mr_to_the_opt_in_set(ci: dict, run_ci_jobs: set[str]) -> None:
    assert pipeline_jobs(ci, {**MR, **RUN_CI}) == run_ci_jobs | {"be-tests-mr"}


# ── opt-in pipelines (RUN_CI) ────────────────────────────────────────────────────────────────────────

def test_opt_in_pipeline_holds_the_assurance_suite_and_never_be_tests_mr(ci: dict, run_ci_jobs: set[str]) -> None:
    assert "be-tests-mr" not in run_ci_jobs
    for name in ("assurance-bootstrap", "assurance-selftest", "be-checks", "be-tests", "fe-checks", "conformance-gate",
                 "bff-checks", "rust-checks", "contracts-check", "error-contract-check", "cowork-tauri-checks"):
        assert name in run_ci_jobs, name
    assert not run_ci_jobs & POST_MERGE_JOBS
    assert not {name for name in run_ci_jobs if name.startswith("prod-")}


def test_opt_in_by_api_trigger_and_schedule_is_unchanged(ci: dict, run_ci_jobs: set[str]) -> None:
    for source in ("api", "trigger", "pipeline"):
        assert pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": source, **BRANCH, **RUN_CI}) == run_ci_jobs
    assert pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "web", **BRANCH, **RUN_CI}) == run_ci_jobs | {"pages"}  # source-scoped
    scheduled = pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "schedule", **RUN_CI, "CI_COMMIT_BRANCH": "main"})
    assert {"chaos-weekly", "redteam-24x7"} <= scheduled and "be-tests-mr" not in scheduled


def test_without_opt_in_nothing_else_creates_a_pipeline(ci: dict) -> None:
    for context in ({"CI_PIPELINE_SOURCE": "web", **BRANCH}, {"CI_PIPELINE_SOURCE": "schedule", **BRANCH},
                    {"CI_PIPELINE_SOURCE": "push", **BRANCH}, {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_TAG": "v1.0.0"},
                    {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "main", "CI_COMMIT_REF_PROTECTED": "true"}):
        assert pipeline_jobs(ci, context) is None, context


# ── no duplicate pipeline for one push ───────────────────────────────────────────────────────────────

def test_a_push_to_a_branch_with_an_open_mr_creates_no_branch_pipeline(ci: dict) -> None:
    push = {"CI_PIPELINE_SOURCE": "push", **BRANCH, **OPEN_MR}
    assert pipeline_jobs(ci, push) is None
    assert pipeline_jobs(ci, {**push, **RUN_CI}) is None  # the MR pipeline replaces it, opted in or not


def test_a_push_to_a_branch_without_an_mr_opted_in_still_creates_its_pipeline(ci: dict, run_ci_jobs: set[str]) -> None:
    assert pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "push", **BRANCH, **RUN_CI}) == run_ci_jobs


def test_web_and_api_pipelines_are_not_blocked_by_an_open_mr(ci: dict, run_ci_jobs: set[str]) -> None:
    for source in ("api", "trigger"):
        assert pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": source, **BRANCH, **OPEN_MR, **RUN_CI}) == run_ci_jobs
    web = pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "web", **BRANCH, **OPEN_MR, **RUN_CI})
    assert web == run_ci_jobs | {"pages"}


# ── the post-merge pipeline of `ci` is untouched ─────────────────────────────────────────────────────

def test_push_to_ci_holds_exactly_the_post_merge_jobs_with_or_without_the_release_mr_open(ci: dict) -> None:
    push_ci = {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "ci", "CI_COMMIT_REF_PROTECTED": "true"}
    assert pipeline_jobs(ci, push_ci) == POST_MERGE_JOBS
    # `ci` is the source branch of the open release MR ci -> main: the duplicate rule must not swallow the pipeline
    assert pipeline_jobs(ci, {**push_ci, **OPEN_MR}) == POST_MERGE_JOBS


# ── the auto-deploy schedule of `ci` (#2679) is untouched, and R-3's rules do not swallow it ─────────

def test_the_auto_deploy_schedule_on_ci_holds_exactly_plan_and_run(ci: dict) -> None:
    assert pipeline_jobs(ci, AUTO_DEPLOY) == AUTO_DEPLOY_JOBS
    # `ci` is the source branch of the open release MR ci -> main, so $CI_OPEN_MERGE_REQUESTS is set on its
    # schedule too: the duplicate rule (push only) must not swallow it
    assert pipeline_jobs(ci, {**AUTO_DEPLOY, **OPEN_MR}) == AUTO_DEPLOY_JOBS
    # equal sets already exclude perf-gate / chaos-weekly / redteam-24x7 / be-tests-mr / the post-merge jobs


def test_the_auto_deploy_schedule_needs_its_variable_the_ci_branch_and_the_schedule_source(ci: dict) -> None:
    assert pipeline_jobs(ci, {**AUTO_DEPLOY, "AUTO_DEPLOY_EKS": "false"}) is None
    assert pipeline_jobs(ci, {**AUTO_DEPLOY, "CI_COMMIT_BRANCH": "feat/1-x"}) is None
    assert pipeline_jobs(ci, {**AUTO_DEPLOY, "CI_PIPELINE_SOURCE": "web"}) is None
    assert pipeline_jobs(ci, {**AUTO_DEPLOY, "CI_PIPELINE_SOURCE": "api"}) is None


def test_the_auto_deploy_jobs_start_in_no_other_pipeline(ci: dict, run_ci_jobs: set[str]) -> None:
    push_ci = {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "ci", "CI_COMMIT_REF_PROTECTED": "true"}
    for context in (MR, {**MR, **RUN_CI}, {**MR, "AUTO_DEPLOY_EKS": "true"}, push_ci, {**push_ci, "AUTO_DEPLOY_EKS": "true"},
                    {"CI_PIPELINE_SOURCE": "push", **BRANCH, **RUN_CI}, {"CI_PIPELINE_SOURCE": "web", **BRANCH, **RUN_CI}):
        assert not pipeline_jobs(ci, context) & AUTO_DEPLOY_JOBS, context
    assert not run_ci_jobs & AUTO_DEPLOY_JOBS


def test_a_merge_request_into_ci_keeps_only_be_tests_mr_while_the_schedule_variable_is_set(ci: dict) -> None:
    assert pipeline_jobs(ci, {**MR, "AUTO_DEPLOY_EKS": "true"}) == {"be-tests-mr"}
    assert pipeline_jobs(ci, {**MR_TO_MAIN, "AUTO_DEPLOY_EKS": "true"}) is None


def test_the_auto_deploy_schedule_does_not_change_the_other_ci_and_main_pipelines(ci: dict) -> None:
    push_ci = {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "ci", "CI_COMMIT_REF_PROTECTED": "true"}
    assert pipeline_jobs(ci, {**push_ci, "AUTO_DEPLOY_EKS": "true"}) == POST_MERGE_JOBS
    assert pipeline_jobs(ci, {**AUTO_DEPLOY, **RUN_CI}) is not None  # an opted-in schedule on ci still creates a pipeline
    scheduled = pipeline_jobs(ci, {"CI_PIPELINE_SOURCE": "schedule", **RUN_CI, "CI_COMMIT_BRANCH": "main"})
    assert {"chaos-weekly", "redteam-24x7"} <= scheduled and not scheduled & AUTO_DEPLOY_JOBS


# ── prod CD is untouched ─────────────────────────────────────────────────────────────────────────────

def test_prod_cd_pipeline_on_main_has_the_suite_and_prod_jobs_but_not_be_tests_mr(ci: dict, run_ci_jobs: set[str]) -> None:
    main = {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "main", "CI_COMMIT_REF_PROTECTED": "true"}
    assert pipeline_jobs(ci, main) is None  # switch unset
    jobs = pipeline_jobs(ci, {**main, "PROD_CD_ENABLED": "true"})
    assert {"assurance-bootstrap", "prod-secret-scan", "prod-build"} <= jobs
    assert "be-tests-mr" not in jobs and not jobs & POST_MERGE_JOBS


# ── the assertions above are sensitive: each one goes red when its guard is taken away ───────────────

def test_the_target_branch_condition_is_what_keeps_an_mr_into_main_out(ci: dict) -> None:
    mutated = copy.deepcopy(ci)
    mr_rule = {"if": '$CI_PIPELINE_SOURCE == "merge_request_event" && $CI_MERGE_REQUEST_TARGET_BRANCH_NAME == "ci"'}
    plain = {"if": '$CI_PIPELINE_SOURCE == "merge_request_event"'}
    for rules in (mutated["workflow"]["rules"], mutated["be-tests-mr"]["rules"]):
        rules[rules.index(mr_rule)] = plain
    assert pipeline_jobs(mutated, MR_TO_MAIN) == {"be-tests-mr"} and pipeline_jobs(ci, MR_TO_MAIN) is None
    only_workflow = copy.deepcopy(ci)  # the job rule alone must also hold: an opted-in MR into main gets no be-tests-mr
    only_workflow["be-tests-mr"]["rules"] = [plain]
    assert "be-tests-mr" in pipeline_jobs(only_workflow, {**MR_TO_MAIN, **RUN_CI})
    assert "be-tests-mr" not in pipeline_jobs(ci, {**MR_TO_MAIN, **RUN_CI})


def test_a_job_that_regains_an_mr_rule_starts_on_every_mr(ci: dict) -> None:
    mutated = copy.deepcopy(ci)
    mutated["bff-checks"]["rules"].append({"if": '$CI_PIPELINE_SOURCE == "merge_request_event"'})
    assert pipeline_jobs(mutated, MR) == {"be-tests-mr", "bff-checks"} != pipeline_jobs(ci, MR)


def test_without_the_duplicate_rule_an_opted_in_push_on_an_mr_branch_doubles_the_pipeline(ci: dict) -> None:
    mutated = copy.deepcopy(ci)
    rules = mutated["workflow"]["rules"]
    rules.remove(next(rule for rule in rules if rule.get("when") == "never" and "CI_OPEN_MERGE_REQUESTS" in rule["if"]))
    assert pipeline_jobs(mutated, {"CI_PIPELINE_SOURCE": "push", **BRANCH, **OPEN_MR, **RUN_CI}) is not None


def test_the_duplicate_rule_in_front_of_push_to_ci_would_swallow_the_post_merge_pipeline(ci: dict) -> None:
    mutated = copy.deepcopy(ci)
    rules = mutated["workflow"]["rules"]
    dup = next(rule for rule in rules if rule.get("when") == "never" and "CI_OPEN_MERGE_REQUESTS" in rule["if"])
    rules.remove(dup)
    rules.insert(0, dup)
    push_ci = {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "ci", "CI_COMMIT_REF_PROTECTED": "true", **OPEN_MR}
    assert pipeline_jobs(mutated, push_ci) is None and pipeline_jobs(ci, push_ci) == POST_MERGE_JOBS


def test_without_its_workflow_rule_the_auto_deploy_schedule_creates_no_pipeline(ci: dict) -> None:
    mutated = copy.deepcopy(ci)
    rules = mutated["workflow"]["rules"]
    rules.remove(next(rule for rule in rules if "AUTO_DEPLOY_EKS" in rule["if"]))
    assert pipeline_jobs(mutated, AUTO_DEPLOY) is None and pipeline_jobs(ci, AUTO_DEPLOY) == AUTO_DEPLOY_JOBS


def test_a_duplicate_rule_without_its_push_condition_would_swallow_the_auto_deploy_schedule(ci: dict) -> None:
    mutated = copy.deepcopy(ci)
    rules = mutated["workflow"]["rules"]
    dup = next(rule for rule in rules if rule.get("when") == "never" and "CI_OPEN_MERGE_REQUESTS" in rule["if"])
    dup["if"] = "$CI_COMMIT_BRANCH && $CI_OPEN_MERGE_REQUESTS"
    rules.remove(dup)
    rules.insert(0, dup)
    assert pipeline_jobs(mutated, {**AUTO_DEPLOY, **OPEN_MR}) is None and pipeline_jobs(ci, {**AUTO_DEPLOY, **OPEN_MR})


# ── the evaluator itself ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("expression", "env", "expected"), [
    ('$A == "x"', {"A": "x"}, True),
    ('$A == "x"', {}, False),
    ("$A != \"x\"", {}, True),
    ("$A && $B", {"A": "1"}, False),
    ("$A && $B || $C", {"C": "1"}, True),
    (r"$T =~ /-rc\./", {"T": "v1-rc.2"}, True),
    (r"$T =~ /-rc\./", {"T": "v1"}, False),
    ("$T =~ /-rc\\./", {}, False),
    ('($A == "1" || $B == "2") && $C', {"B": "2", "C": "y"}, True),
])
def test_the_rule_evaluator(expression: str, env: dict[str, str], expected: bool) -> None:
    assert evaluate(expression, env) is expected
