"""Tighten proposals: a stronger statement of a formalized theorem becomes a variant node, checked as a
formalization plus a fixed implication check (equivalence/implies_original). Rejected or dry-run proposals leave
no node behind."""

from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import pytest
import yaml

from checks import _framework as framework
from dagtool import proposals as pr
from dagtool.model import load_dag
from dagtool.verdict_report import build

from test_proofs import LEAN_OK, REPO
from test_proposals import NS, TID, quiet, repo, submit, tree  # noqa: F401

NEW = TID + "_tighter1"
NEW_NS = NS + "_tighter1"


def formalized(repo):  # noqa: F811
    rows = pr.apply(repo, submit(repo), run_checks=False, echo=quiet)
    assert rows[0]["outcome"] == "formalized"
    shutil.rmtree(repo / "in")
    return load_dag(repo)


def tighten(repo, **over):  # noqa: F811
    d = repo / "tin" / NEW
    d.mkdir(parents=True, exist_ok=True)
    prop = {"node": NEW, "outcome": "formalized", "variant_of": TID, "title": "Counts add, with equality",
            "statement": "For a <= b, a + (b - a) = b and b - a <= b.", "lean_decl": f"{NEW_NS}.tighter",
            "witness": f"{NEW_NS}.tighter_nonvacuous", "implies_original": f"{NEW_NS}.implies_original", **over}
    (d / "proposal.json").write_text(json.dumps(prop))
    (d / "theorem.lean").write_text(f"namespace {NEW_NS}\n"
                                    "theorem tighter (a b : Nat) (h : a ≤ b) : a + (b - a) = b ∧ b - a ≤ b := by omega\n"
                                    "theorem tighter_nonvacuous : ∃ a b : Nat, a ≤ b := ⟨0, 0, Nat.le_refl 0⟩\n"
                                    "theorem implies_original : (∀ (a b : Nat), a ≤ b → a + (b - a) = b ∧ b - a ≤ b) → "
                                    "∀ (a b : Nat), a ≤ b → a + (b - a) = b := fun h a b hab => (h a b hab).1\n"
                                    f"end {NEW_NS}\n")
    (d / "suite.json").write_text(json.dumps({"claim_type": "exact_statement", "checks": [
        {"test": "finite/exhaustive", "name": "small", "params": {"predicate": "checks.py:holds",
         "domain": {"a": {"range": [0, 9]}, "b": {"range": [0, 9]}}}, "rationale": "every small a, b"}]}))
    (d / "checks.py").write_text("def holds(a, b):\n    return a > b or (a + (b - a) == b and b - a <= b)\n")
    return d


def test_targets_and_brief(repo):  # noqa: F811
    dag = formalized(repo)
    assert [n.id for n in pr.tighten_targets(dag)] == [TID]
    b = pr.describe_tighten(dag, dag.nodes[TID])
    assert b["node"] == NEW and b["variant_of"] == TID and b["namespace"] == NEW_NS
    assert b["original_decl"] == f"{NS}.counts_add" and "equivalence/implies_original" in b["checks_run"]
    assert b["proposal_format"]["proposal.json"]["variant_of"] == TID


def test_dry_run_leaves_nothing_and_apply_creates_the_variant(repo):  # noqa: F811
    formalized(repo)
    before = tree(repo)
    fb = pr.feedback(repo, tighten(repo), run_checks=False)
    assert fb["outcome"] == "formalized" and fb["accepted"] and fb["variant_of"] == TID
    shutil.rmtree(repo / "tin")
    assert tree(repo) == before and NEW not in load_dag(repo).nodes
    rows = pr.apply(repo, tighten(repo).parent, run_checks=False, echo=quiet)
    assert rows[0]["outcome"] == "formalized", rows
    dag = load_dag(repo)
    n = dag.nodes[NEW]
    assert n.lean_decl == f"{NEW_NS}.tighter" and "tighter" in n.tags
    assert {"node": TID, "kind": "variant_of"} in n.raw["depends_on"]
    imp = next(c for c in n.checks if c.name == "implies-original")
    assert imp.params == {"original": f"{NS}.counts_add", "proof": f"{NEW_NS}.implies_original"}
    assert pr.next_variant_id(dag, dag.nodes[TID]) == TID + "_tighter2"
    assert NEW not in {x.id for x in pr.tighten_targets(dag)}           # a variant is not tightened again


@pytest.mark.parametrize("over,needle", [({"node": TID + "_tighter7"}, "the next variant"),
                                         ({"implies_original": "Other.x"}, "implies_original must be"),
                                         ({"variant_of": "core.additivity"}, "variant_of must be"),
                                         ({"title": ""}, "needs a title"), ({"outcome": "unproved"}, "must be a formalization")])
def test_bad_tighten_proposals_are_refused(repo, over, needle):  # noqa: F811
    formalized(repo)
    d = tighten(repo, **over)
    if "node" in over:
        d = d.rename(d.parent / over["node"])
    fb = pr.feedback(repo, d, run_checks=False)
    assert fb["outcome"] == "rejected" and needle in fb["reason"], fb
    assert not list((repo / "dag/nodes/papers/p_abc").glob("*_tighter*"))


def test_the_report_names_the_variant(repo):  # noqa: F811
    formalized(repo)
    fb = pr.feedback(repo, tighten(repo), run_checks=False)
    rep = build(load_dag(repo), NEW, feedback=fb)
    assert rep["theorem_id"] == NEW and rep["variant_of"] == TID and rep["title"] == "Counts add, with equality"


IMPLIES = """namespace Probe.Imp
theorem orig (a b : Nat) (h : a ≤ b) : a + (b - a) = b := by omega
theorem new (a b : Nat) (h : a ≤ b) : a + (b - a) = b ∧ b - a ≤ b := by omega
theorem good : (∀ (a b : Nat), a ≤ b → a + (b - a) = b ∧ b - a ≤ b) → ∀ (a b : Nat), a ≤ b → a + (b - a) = b :=
  fun h a b hab => (h a b hab).1
theorem cheat : (∀ (a b : Nat), a ≤ b → a + (b - a) = b ∧ b - a ≤ b) → ∀ (a b : Nat), a ≤ b → a + (b - a) = b :=
  fun _ => orig
theorem wrong : (∀ (a b : Nat), a ≤ b → a + (b - a) = b) → ∀ (a b : Nat), a ≤ b → a + (b - a) = b ∧ b - a ≤ b :=
  fun h a b hab => ⟨h a b hab, Nat.sub_le b a⟩
end Probe.Imp
"""


@pytest.mark.skipif(not LEAN_OK, reason="Lean (lake) not installed")
def test_implication_needs_the_exact_type_and_no_use_of_the_original_proof(tmp_path):
    root = tmp_path
    shutil.copytree(REPO / "lean", root / "lean", ignore=shutil.ignore_patterns("Papers"))
    (root / "lean/MBQC.lean").write_text("\n".join(l for l in (REPO / "lean/MBQC.lean").read_text().splitlines()
                                                   if "MBQC.Papers." not in l) + "\nimport MBQC.ZzImp\n")
    (root / "lean/MBQC/ZzImp.lean").write_text(IMPLIES)
    (root / "dag/schema").mkdir(parents=True)
    shutil.copy(REPO / "dag/schema/node.schema.json", root / "dag/schema")
    (root / "requirements.txt").write_text("numpy==1\n")
    checks = [{"test": "equivalence/implies_original", "name": n, "params": {"original": "Probe.Imp.orig",
                                                                              "proof": f"Probe.Imp.{n}"}}
              for n in ("good", "cheat", "wrong")]
    (root / "dag/nodes/core").mkdir(parents=True)
    (root / "dag/nodes/core/core.imp.yaml").write_text(yaml.safe_dump(
        {"id": "core.imp", "kind": "core", "title": "Implication probe", "statement": "stronger", "lean_decl": "Probe.Imp.new",
         "checks": checks}))
    dag = load_dag(root)
    c = SimpleNamespace(root=root, cache={}, quick=False, dag=dag)
    n = dag.nodes["core.imp"]
    res = {s.name: framework.module("equivalence/implies_original").run(n, s.params, c) for s in n.checks}
    assert res["good"].outcome == "pass", res["good"]
    assert res["cheat"].outcome == "fail" and "reaches the proof" in res["cheat"].summary
    assert res["wrong"].outcome == "fail" and "does not state" in res["wrong"].summary
