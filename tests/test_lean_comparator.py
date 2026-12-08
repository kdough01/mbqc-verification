"""lean/comparator: the verdict logic, with Lake stubbed out (CI runs the real thing on formal/)."""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from checks.lean import _formal, comparator

THEOREMS = ["GraphState.ClusterFromHexagonal.convex", "GraphState.ClusterFromHexagonal.size"]
CONFIG = "MBQCChallenges/ChallengeJsons/Universality/ClusterFromHexagonal.json"


def make_project(tmp_path, **overrides):
    root = tmp_path / "formal"
    (root / "MBQCChallenges/ChallengeJsons/Universality").mkdir(parents=True)
    (root / "lakefile.toml").write_text('name = "x"\n')
    (root / "lean-toolchain").write_text("leanprover/lean4:v4.35.0\n")
    cfg = {"challenge_module": "MBQCChallenges.Universality.ClusterFromHexagonal",
           "solution_module": "MBQCDiscoveries.Universality.ClusterFromHexagonal",
           "theorem_names": THEOREMS, "definition_names": ["GraphState.ClusterFromHexagonal.cost"],
           "permitted_axioms": ["propext", "Quot.sound", "Classical.choice"], "allow_disproofs": False} | overrides
    (root / CONFIG).write_text(json.dumps(cfg))
    return SimpleNamespace(root=tmp_path, cache={})


def fake_lake(axioms_out: str, comparator_out: str = "Lean default kernel accepts the solution\nYour solution is okay!\n",
              comparator_rc: int = 0, build_rc: int = 0):
    calls = []

    def run(args, cwd, timeout=3600):
        calls.append(args[1:])
        if args[1] == "build":
            return subprocess.CompletedProcess(args, build_rc, "", "error: boom" if build_rc else "")
        if args[1] == "env":
            return subprocess.CompletedProcess(args, 0, axioms_out, "")
        if args[1] == "comparator":
            return subprocess.CompletedProcess(args, comparator_rc, comparator_out, "")
        raise AssertionError(args)
    return run, calls


STANDARD = "\n".join(f"'{t}' depends on axioms: [propext, Classical.choice, Quot.sound]" for t in THEOREMS)


@pytest.fixture(autouse=True)
def no_sandbox_probe(monkeypatch):
    monkeypatch.setattr(_formal, "lake", lambda: "lake")
    monkeypatch.setattr(_formal, "sandbox_works", lambda: False)


def test_passes_and_records_axioms_and_the_unsandboxed_run(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, calls = fake_lake(STANDARD)
    monkeypatch.setattr(_formal, "_run", run)
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "pass" and r.grants == "proved"
    assert r.evidence["axioms"][THEOREMS[0]] == ["Classical.choice", "Quot.sound", "propext"]
    assert r.evidence["sandboxed"] is False and "unsandboxed" in r.summary
    assert ["comparator", "--config", CONFIG, "--inadvisably-no-sandbox"] in calls
    assert r.evidence["pins"]["toolchain"] == "leanprover/lean4:v4.35.0"


def test_sorry_fails_before_the_comparator_runs(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, calls = fake_lake(STANDARD.replace("Quot.sound]", "Quot.sound, sorryAx]", 1))
    monkeypatch.setattr(_formal, "_run", run)
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "fail" and "sorry" in r.summary
    assert not any(c[0] == "comparator" for c in calls)


def test_an_undeclared_axiom_fails(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, _ = fake_lake(STANDARD.replace("propext,", "propext, MyAxiom,", 1))
    monkeypatch.setattr(_formal, "_run", run)
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "fail" and "MyAxiom" in r.summary


def test_a_theorem_lean_did_not_report_fails(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, _ = fake_lake(STANDARD.splitlines()[0])
    monkeypatch.setattr(_formal, "_run", run)
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "fail" and THEOREMS[1] in r.summary


def test_facts_are_checked_by_rfl_and_a_wrong_one_fails(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, calls = fake_lake(STANDARD)
    sources = []

    def run_with_facts(args, cwd, timeout=3600):
        if args[1] == "env":
            src = (cwd / args[-1]).read_text(encoding="utf-8")
            sources.append(src)
            if src.startswith("import") and "example" in src:
                ok = "= 4 * a * b" in src
                return subprocess.CompletedProcess(args, 0 if ok else 1, "", "" if ok else "error: type mismatch")
        return run(args, cwd, timeout)
    monkeypatch.setattr(_formal, "_run", run_with_facts)
    good = "∀ a b : ℕ, GraphState.ClusterFromHexagonal.cost a b = 4 * a * b"
    r = comparator.run(None, {"config": CONFIG, "facts": [good]}, ctx)
    assert r.outcome == "pass" and r.evidence["facts"] == [good]
    assert any("example : " + good in s and "rfl" in s for s in sources)
    bad = "∀ a b : ℕ, GraphState.ClusterFromHexagonal.cost a b = 3 * a * b"
    r = comparator.run(None, {"config": CONFIG, "facts": [bad]}, make_project(tmp_path / "again"))
    assert r.outcome == "fail" and "rfl" in r.summary


def test_a_further_proof_is_held_to_the_same_frozen_statement_under_its_own_module(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    root = tmp_path / "formal"
    alt = "MBQCDiscoveries.Universality.ClusterFromHexagonalProof2"
    (root / "MBQCDiscoveries/Universality").mkdir(parents=True)
    (root / "MBQCDiscoveries/Universality/ClusterFromHexagonalProof2.lean").write_text("-- proof 2\n")
    run, calls = fake_lake(STANDARD)
    seen = {}

    def spy(args, cwd, timeout=3600):
        if args[1] == "comparator":
            cfg_file = cwd / args[3]
            seen["config"] = json.loads(cfg_file.read_text())
            seen["path"] = cfg_file
        if args[1] == "env":
            seen.setdefault("imports", []).append((cwd / args[-1]).read_text().splitlines()[0])
        return run(args, cwd, timeout)
    monkeypatch.setattr(_formal, "_run", spy)
    r = comparator.run(None, {"config": CONFIG, "solution": alt, "approach": "induction on rows"}, ctx)
    assert r.outcome == "pass"
    assert ["build", alt] in calls and seen["imports"] == [f"import {alt}"]
    original = json.loads((root / CONFIG).read_text())
    assert seen["config"] == original | {"solution_module": alt}          # same statement, theorems and holes
    assert not seen["path"].exists() and seen["path"] != root / CONFIG     # a temporary copy, removed after
    assert r.evidence["solution_module"] == alt and r.evidence["approach"] == "induction on rows"
    assert r.evidence["solution_file"] == "formal/MBQCDiscoveries/Universality/ClusterFromHexagonalProof2.lean"


def test_the_challenge_module_is_not_accepted_as_a_further_proof(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    monkeypatch.setattr(_formal, "_run", lambda *a, **k: pytest.fail("Lean should not run"))
    r = comparator.run(None, {"config": CONFIG, "solution": "MBQCChallenges.Universality.ClusterFromHexagonal"}, ctx)
    assert r.outcome == "fail" and "no solution" in r.summary


def test_each_comparator_check_is_listed_as_a_proof():
    import dataclasses
    from dagtool.model import CheckSpec, load_dag
    from dagtool.render import comparator_proofs
    dag = load_dag()
    node = dag.nodes["op1.cluster_from_hexagonal"]
    first = comparator_proofs(node, dag.root)
    assert [(p["index"], p["decl"], p["check"]) for p in first] == [
        (1, "MBQCDiscoveries.Universality.ClusterFromHexagonal", "lean")]
    assert first[0]["file"] == "formal/MBQCDiscoveries/Universality/ClusterFromHexagonal.lean"
    second = CheckSpec(test="lean/comparator", name="lean-2", params={
        "config": node.checks[0].params["config"], "solution": "MBQCDiscoveries.Universality.Other",
        "approach": "a different sweep"})
    two = comparator_proofs(dataclasses.replace(node, checks=[*node.checks, second]), dag.root)
    assert [(p["index"], p["decl"], p["check"], p["approach"], p["file"]) for p in two][1] == (
        2, "MBQCDiscoveries.Universality.Other", "lean-2", "a different sweep", None)


def test_comparator_rejection_fails(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, _ = fake_lake(STANDARD, comparator_out="theorem statement mismatch", comparator_rc=1)
    monkeypatch.setattr(_formal, "_run", run)
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "fail" and "rejected" in r.summary


def test_build_failure_fails(tmp_path, monkeypatch):
    ctx = make_project(tmp_path)
    run, _ = fake_lake(STANDARD, build_rc=1)
    monkeypatch.setattr(_formal, "_run", run)
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "fail" and "lake build" in r.summary


@pytest.mark.parametrize("override, words", [
    ({"allow_disproofs": True}, "disproofs"),
    ({"permitted_axioms": ["propext", "sorryAx"]}, "non-standard"),
    ({"solution_module": "MBQCChallenges.Universality.ClusterFromHexagonal"}, "no solution"),
])
def test_permissive_configurations_are_refused_without_running_lean(tmp_path, monkeypatch, override, words):
    ctx = make_project(tmp_path, **override)
    monkeypatch.setattr(_formal, "_run", lambda *a, **k: pytest.fail("Lean should not run"))
    r = comparator.run(None, {"config": CONFIG}, ctx)
    assert r.outcome == "fail" and words in r.summary


def test_missing_project_is_an_error(tmp_path):
    r = comparator.run(None, {"config": CONFIG, "project": "nowhere"}, SimpleNamespace(root=tmp_path, cache={}))
    assert r.outcome == "error"


def test_the_formal_nodes_name_their_lean_files_so_edits_make_evidence_stale():
    from dagtool.model import load_dag
    dag = load_dag()
    users = [n for n in dag.nodes.values() if any(c.test == "lean/comparator" for c in n.checks)]
    assert users, "no node runs lean/comparator"
    for n in users:
        project = next(c.params.get("project", "formal") for c in n.checks if c.test == "lean/comparator")
        lean_files = {p.relative_to(dag.root).as_posix() for p in (dag.root / project).rglob("*.lean")
                      if ".lake" not in p.parts}
        assert lean_files <= set(n.code), f"{n.id} does not list {sorted(lean_files - set(n.code))}"
