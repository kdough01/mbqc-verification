"""A bundled paper theorem is split into a family of parts: each part is an open theorem of its own, the family is
as true as its weakest part, and a person can reject the split."""
from __future__ import annotations

import json

import pytest
import yaml

from dagtool import proposals as pr
from dagtool.model import load_dag
from dagtool.status import compute

from test_proposals import TID, repo  # noqa: F401  (the fixture)
from test_status import evidence

PARTS = [
    {"suffix": "same_map", "title": "The pattern realizes the circuit's instrument", "kind": "semantic",
     "statement": "For every input with a reference system, the corrected pattern realizes the same instrument as the circuit."},
    {"suffix": "resources", "title": "Measured ports", "kind": "resource",
     "statement": "The pattern measures exactly M = K + w - n non-data ports, for every K, w and n with n <= K + w."},
    {"suffix": "success", "title": "Success probability", "kind": "error_bound", "depends_on": ["same_map"],
     "statement": "The heralded success probability is at least 1 - eps - p_fail for the stated slack eps."}]
COVER = [{"claim": "realizes the same simulation instrument", "part": "same_map"},
         {"claim": "resource counts", "part": "resources"}, {"claim": "accuracy and success contract", "part": "success"}]


def submit(root, prop, name="in"):
    d = root / name / TID
    d.mkdir(parents=True, exist_ok=True)
    (d / "proposal.json").write_text(json.dumps({"node": TID, "reason": "three claims", **prop}))
    return d


def split(root, **kw):
    return pr.apply_one(root, TID, submit(root, {"outcome": "split", "parts": PARTS, "coverage": COVER, **kw}),
                        echo=lambda *a, **k: None)


def test_a_split_makes_a_family_of_open_parts(repo):  # noqa: F811
    out = split(repo)
    assert out.get("accepted") and out["outcome"] == "split", out
    ids = [f"{TID}__same_map", f"{TID}__resources", f"{TID}__success"]
    assert out["parts"] == ids
    dag = load_dag(repo)
    parent = dag.nodes[TID]
    assert "family" in parent.tags and "open" not in parent.tags
    assert sorted(pr.family_parts(dag, TID)) == sorted(ids)
    assert [n.id for n in pr.open_theorems(dag)] == sorted(ids)            # the parts, not the family
    res = dag.nodes[f"{TID}__resources"]
    assert res.raw["paper"]["part_of"] == TID and res.raw["paper"]["part_kind"] == "resource"
    assert pr.is_part(res) and not pr.splittable(res)                       # one level: parts are not split again
    assert {(e.src, e.kind) for e in dag.edges if e.dst == f"{TID}__success"} == {(f"{TID}__same_map", "uses")}
    d = pr.describe(dag, res)
    assert d["split"]["part_of"] == TID and d["split"]["splittable"] is False
    assert d["split"]["part_of_title"] == "Theorem 1: counts add" and d["split"]["part_kind"] == "resource"


def test_the_family_is_as_true_as_its_weakest_part(repo):  # noqa: F811
    split(repo)
    raw = yaml.safe_load((repo / f"dag/nodes/papers/p_abc/{TID}__resources.yaml").read_text())
    raw["checks"] = [{"test": "finite/exhaustive", "name": "small", "params": {"predicate": "x:y", "domain": {"a": {"range": [0, 2]}}}}]
    (repo / f"dag/nodes/papers/p_abc/{TID}__resources.yaml").write_text(yaml.safe_dump(raw))
    params = raw["checks"][0]["params"]
    evidence(repo, f"{TID}__resources", "finite", grants="bounded", name="small", params=params)
    st = compute(load_dag(repo))
    assert st[f"{TID}__resources"].eff_truth == "bounded"
    assert st[TID].eff_truth == "conjecture"                                  # two parts are still open
    evidence(repo, f"{TID}__resources", "finite", outcome="fail", grants="refuted", name="small", params=params)
    st = compute(load_dag(repo))
    assert st[TID].eff_truth == "refuted"                                     # one false part: the theorem is false


def test_bad_splits_are_refused_and_change_nothing(repo):  # noqa: F811
    before = (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text()
    bad = [
        {"parts": PARTS[:1]},                                                             # one part
        {"parts": PARTS + [dict(PARTS[0])]},                                              # duplicate suffix
        {"parts": [dict(PARTS[0], depends_on=["success"]), PARTS[1], PARTS[2]]},         # cycle
        {"parts": [dict(PARTS[0], kind="vibes"), PARTS[1], PARTS[2]]},                   # unknown kind
        {"parts": [dict(PARTS[0], statement="Theorem 1. Counts add up."), PARTS[1], PARTS[2]]},   # the whole theorem
        {"coverage": COVER[:2]},                                                          # a part carries nothing
    ]
    for kw in bad:
        out = split(repo, **kw)
        assert out["outcome"] == "rejected", kw
    assert (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text() == before
    assert sorted(p.name for p in (repo / "dag/nodes/papers/p_abc").iterdir()) == [f"{TID}.yaml"]


def test_no_split_and_dry_runs_change_nothing(repo):  # noqa: F811
    before = (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text()
    out = pr.apply_one(repo, TID, submit(repo, {"outcome": "no_split"}), echo=lambda *a, **k: None)
    assert out == {"node": TID, "dry_run": False, "outcome": "no_split", "reason": "three claims", "accepted": True}
    out = pr.apply_one(repo, TID, submit(repo, {"outcome": "split", "parts": PARTS, "coverage": COVER}, "dry"),
                       dry_run=True, echo=lambda *a, **k: None)
    assert out["outcome"] == "split" and out["dry_run"]
    assert (repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text() == before
    assert len(list((repo / "dag/nodes/papers/p_abc").iterdir())) == 1


def test_a_person_rejects_a_split(repo):  # noqa: F811
    before = yaml.safe_load((repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text())
    split(repo)
    out = pr.apply_one(repo, TID, submit(repo, {"outcome": "unsplit", "reason": "the parts miss the slack"}, "undo"),
                       echo=lambda *a, **k: None)
    assert out["accepted"] and out["outcome"] == "unsplit" and len(out["removed"]) == 3
    after = yaml.safe_load((repo / f"dag/nodes/papers/p_abc/{TID}.yaml").read_text())
    assert "family" not in after["tags"] and "open" in after["tags"] and "depends_on" not in after
    assert after["tags"] == before["tags"] + ["split-rejected"]
    assert {k: v for k, v in after.items() if k not in ("notes", "tags")} == {k: v for k, v in before.items() if k not in ("notes", "tags")}
    dag = load_dag(repo)
    assert [n.id for n in pr.open_theorems(dag)] == [TID]
    assert not pr.splittable(dag.nodes[TID])                                 # a rejected split is not proposed again
    assert split(repo)["outcome"] == "rejected"


def test_unsplit_is_refused_once_a_part_has_lean(repo):  # noqa: F811
    split(repo)
    f = repo / f"dag/nodes/papers/p_abc/{TID}__resources.yaml"
    raw = yaml.safe_load(f.read_text())
    raw["lean_decl"] = "MBQC.Papers.Paper_p_abc.T_x.thm"
    f.write_text(yaml.safe_dump(raw))
    out = pr.apply_one(repo, TID, submit(repo, {"outcome": "unsplit", "reason": "no"}, "undo"), echo=lambda *a, **k: None)
    assert out["outcome"] == "rejected" and "already formalized" in out["reason"]


def test_a_theorem_closed_as_a_nonresult_can_still_be_split(repo):  # noqa: F811
    f = repo / f"dag/nodes/papers/p_abc/{TID}.yaml"
    raw = yaml.safe_load(f.read_text())
    raw["tags"] = ["paper", "not-formalizable"]                               # one claim needed missing semantics
    f.write_text(yaml.safe_dump(raw))
    dag = load_dag(repo)
    assert pr.open_theorems(dag) == [] and [n.id for n in pr.split_targets(dag)] == [TID]
    assert split(repo)["outcome"] == "split"
    after = yaml.safe_load(f.read_text())
    assert "family" in after["tags"] and "not-formalizable" not in after["tags"]
    raw["tags"] = ["paper", "formalized"]
    f.write_text(yaml.safe_dump(raw))
    assert not pr.splittable(load_dag(repo).nodes[TID])                      # formalized theorems are not split
