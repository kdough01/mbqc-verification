"""Bound records: a theorem's own bound is recorded and checked by the verifier (bound/holds), and an improvement is
a variant node whose bound is never worse and somewhere better (bound/improves), with its gain recorded."""
from __future__ import annotations

import json

import yaml

from checks._framework import ROOT  # noqa: F401  (the checks package is importable)
from dagtool import proposals as pr
from dagtool.model import load_dag
from dagtool.status import compute

from test_proposals import TID, repo  # noqa: F401  (the fixture)

FUNCS = """
def quantity(K, w, n):
    return K + w - n          # what the construction measures

def bound(K, w, n):
    return K + w              # the paper's bound
"""
BETTER = """
def quantity(K, w, n):
    return K + w - n

def bound(K, w, n):
    return K + w - n          # tight
"""
WORSE = """
def quantity(K, w, n):
    return K + w - n

def bound(K, w, n):
    return K + w + 1
"""
WRONG = """
def quantity(K, w, n):
    return K + w - n

def bound(K, w, n):
    return K                  # does not hold when w > n
"""
DOMAIN = {"K": {"range": [1, 6]}, "w": {"range": [1, 4]}, "n": {"range": [1, 4]}}
REC = {"quantity": "measured non-data ports", "direction": "upper", "expression": "K + w",
       "domain": DOMAIN, "source": "Theorem 1, eq. (3)", "construction": "the streamed pattern"}


def submit(root, node, prop, checks_py, name="in"):
    d = root / name / node.replace(".", "_")
    d.mkdir(parents=True, exist_ok=True)
    (d / "proposal.json").write_text(json.dumps({"node": node, "reason": "the paper's bound", **prop}))
    if checks_py is not None:
        (d / "checks.py").write_text(checks_py)
    return d


def record(root, checks_py=FUNCS, dry_run=False, **rec):
    return pr.apply_one(root, TID, submit(root, TID, {"outcome": "bound", "bound": {**REC, **rec}}, checks_py),
                        dry_run=dry_run, echo=lambda *a, **k: None)


def improve(root, node, checks_py=BETTER, name="in2", **rec):
    prop = {"outcome": "improve", "bound": {**REC, "expression": "K + w - n", **rec},
            "statement": "The streamed pattern measures at most K + w - n non-data ports, which is tight."}
    return pr.apply_one(root, node, submit(root, node, prop, checks_py, name=name), echo=lambda *a, **k: None)


def test_a_bound_record_is_checked_by_the_verifier(repo):  # noqa: F811
    assert TID in {n.id for n in pr.bound_targets(load_dag(repo))}
    out = record(repo)
    assert out.get("accepted") and out["outcome"] == "bound_recorded", out
    assert [c["test"] for c in out["checks"]] == ["bound/holds"] and out["checks"][0]["outcome"] == "pass"
    dag = load_dag(repo)
    node = dag.nodes[TID]
    assert node.raw["bound"]["expression"] == "K + w" and "bound-record" in node.tags and "open" not in node.tags
    assert f"dag/predicates/{TID}.py" in node.code
    assert compute(dag)[TID].eff_truth == "bounded"
    assert TID not in {n.id for n in pr.bound_targets(dag)}
    assert TID in {n.id for n in pr.improve_targets(dag)}


def test_a_bound_that_does_not_hold_is_refused_and_changes_nothing(repo):  # noqa: F811
    before = (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text()
    out = record(repo, checks_py=WRONG, expression="K")
    assert out["outcome"] == "rejected" and "checks did not pass" in out["reason"], out
    assert (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text() == before
    assert not (repo / f"dag/predicates/{TID}.py").exists()
    assert not (repo / "dag" / "evidence" / TID).exists()


def test_bad_records_are_refused(repo):  # noqa: F811
    for checks_py, rec, why in [
        (None, {}, "checks.py is required"),
        ("import os\n" + FUNCS, {}, "refused"),
        ("def quantity(K, w, n):\n    return 1\n", {}, "must define bound"),
        (FUNCS, {"direction": "sideways"}, "direction"),
        (FUNCS, {"domain": {"K": {"range": [0, 1000]}, "w": {"range": [0, 1000]}}}, "points"),
    ]:
        out = record(repo, checks_py=checks_py, **rec)
        assert out["outcome"] == "rejected" and why in out["reason"], (why, out)
    assert "bound" not in load_dag(repo).nodes[TID].raw


def test_a_dry_run_restores_everything(repo):  # noqa: F811
    before = (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text()
    out = record(repo, dry_run=True)
    assert out.get("accepted"), out
    assert (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text() == before
    assert not (repo / f"dag/predicates/{TID}.py").exists() and not (repo / "dag" / "evidence" / TID).exists()


def test_an_improvement_is_a_variant_with_its_gain(repo):  # noqa: F811
    assert record(repo).get("accepted")
    out = improve(repo, TID)
    assert out.get("accepted") and out["outcome"] == "improved", out
    new = f"{TID}_better1"
    assert out["target"] == new and 0 < out["gain"] < 1
    dag = load_dag(repo)
    node = dag.nodes[new]
    assert node.raw["bound"]["improves"] == TID and node.raw["bound"]["root"] == TID
    assert node.raw["bound"]["gain"] == out["gain"]
    assert {(e.src, e.kind) for e in dag.edges if e.dst == new} == {(TID, "variant_of")}
    assert sorted(c.spec.test if hasattr(c, "spec") else c.test for c in node.checks) == ["bound/holds", "bound/improves"]
    st = compute(dag)
    assert st[new].eff_truth == "bounded" and not st[new].stale
    assert [n.id for n in pr.improve_targets(dag)] == [new]          # the chain tip, not the original
    assert [c["node"] for c in pr.chain(dag, node)] == [TID, new]
    d = pr.describe(dag, node)
    assert d["bound"]["proposal.json"]["outcome"] == "improve" and "def bound" in d["bound"]["current_functions"]


def test_an_improvement_must_be_better_and_comparable(repo):  # noqa: F811
    assert record(repo).get("accepted")
    out = improve(repo, TID, checks_py=WORSE, expression="K + w + 1")
    assert out["outcome"] == "rejected" and "bound_improves" in out["reason"], out
    out = improve(repo, TID, checks_py=FUNCS, expression="K + w", name="in3")      # equal everywhere
    assert out["outcome"] == "rejected", out
    out = improve(repo, TID, direction="lower", name="in4")
    assert out["outcome"] == "rejected" and "direction" in out["reason"], out
    out = improve(repo, TID, domain={"K": {"range": [1, 2]}, "w": {"range": [1, 2]}, "n": {"range": [1, 2]}}, name="in5")
    assert out["outcome"] == "rejected" and "same domain" in out["reason"], out
    assert f"{TID}_better1" not in load_dag(repo).nodes


def test_only_a_holding_bound_can_be_improved(repo):  # noqa: F811
    out = improve(repo, TID)
    assert out["outcome"] == "rejected" and "improve-targets" in out["reason"], out


def test_an_improvement_chain_continues_from_its_tip(repo):  # noqa: F811
    assert record(repo).get("accepted")
    mid = """
def quantity(K, w, n):
    return K + w - n

def bound(K, w, n):
    return K + w - n + 1
"""
    assert improve(repo, TID, checks_py=mid, expression="K + w - n + 1").get("accepted")
    out = improve(repo, f"{TID}_better1", name="in3")
    assert out.get("accepted") and out["target"] == f"{TID}_better2", out
    dag = load_dag(repo)
    assert [c["node"] for c in pr.chain(dag, dag.nodes[f"{TID}_better2"])] == [TID, f"{TID}_better1", f"{TID}_better2"]
    old = improve(repo, TID, name="in4")
    assert old["outcome"] == "rejected"                              # the original is no longer the tip


def test_the_site_data_shows_the_bound_and_its_chain(repo):  # noqa: F811
    from dagtool.render import build_data
    assert record(repo).get("accepted") and improve(repo, TID).get("accepted")
    nodes = {n["id"]: n for n in build_data(load_dag(repo), circuits=False)["nodes"]}
    assert nodes[TID]["bound"]["expression"] == "K + w" and nodes[TID]["bound"]["improved_by"] == [f"{TID}_better1"]
    b = nodes[f"{TID}_better1"]["bound"]
    assert b["improves"] == TID and b["gain"] > 0 and [c["node"] for c in b["chain"]] == [TID, f"{TID}_better1"]


def test_the_bank_report_of_an_improvement(repo):  # noqa: F811
    from dagtool.verdict_report import build
    assert record(repo).get("accepted")
    prop = {"outcome": "improve", "bound": {**REC, "expression": "K + w - n"},
            "statement": "The streamed pattern measures at most K + w - n non-data ports, which is tight."}
    fb = pr.feedback(repo, submit(repo, TID, prop, BETTER, name="fb"))
    assert fb["outcome"] == "improved" and f"{TID}_better1" not in load_dag(repo).nodes          # a dry run
    rep = build(load_dag(repo), fb["target"], feedback=fb)
    assert rep["variant_of"] == TID and rep["verdict"] == "proved" and rep["reason"].startswith("bounded by")
    assert rep["bound"]["improves"] == TID and rep["bound"]["gain"] == fb["gain"]
    assert build(load_dag(repo), TID)["bound"]["expression"] == "K + w"
