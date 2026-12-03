"""Published results as reference nodes: an assumption citing the paper, its quote checked against arXiv, linked to
the theorem by a variant_of edge (no trust); removed with the theorem's paper."""
from __future__ import annotations

import json

from dagtool import papers
from dagtool import proposals as pr
from dagtool.model import load_dag
from dagtool.status import compute

from test_proposals import TID, repo  # noqa: F401

ABSTRACT = "We show every weight-k Pauli rotation can be compiled with 2(k-1) CNOT gates and one Rz rotation."
REF = {"arxiv_id": "2301.00001v2", "title": "Compiling Pauli rotations", "year": 2023, "relation": "same_result",
       "quote": "compiled with 2(k-1) CNOT gates and one Rz rotation",
       "statement": "Every weight-k Pauli rotation needs at most 2(k-1) CNOT gates and one Rz rotation."}


def apply(root, node=TID, dry_run=False, abstract=lambda aid: ABSTRACT, **ref):
    prop = {"node": node, "outcome": "reference", "reason": "prior art", "reference": {**REF, **ref}}
    return pr.apply_reference(root, load_dag(root), load_dag(root).nodes[node], prop, dry_run=dry_run,
                              echo=lambda *a: None, abstract=abstract)


def test_a_reference_is_an_assumption_linked_without_trust(repo):  # noqa: F811
    before = compute(load_dag(repo))[TID].eff_truth
    out = apply(repo)
    assert out["outcome"] == "reference_added" and out["target"] == "ref.arxiv_2301_00001", out
    dag = load_dag(repo)
    r = dag.nodes["ref.arxiv_2301_00001"]
    assert r.kind == "assumption" and "reference" in r.tags and "same_result" in r.tags
    assert r.raw["source"]["url"] == "https://arxiv.org/abs/2301.00001" and "2(k-1) CNOT" in r.statement
    assert {(e.src, e.kind) for e in dag.edges if e.dst == r.id} == {(TID, "variant_of")}
    assert compute(dag)[TID].eff_truth == before


def test_a_bad_quote_or_no_network_is_refused(repo):  # noqa: F811
    out = apply(repo, quote="compiled with k CNOT gates and no rotation at all")
    assert out["outcome"] == "rejected" and "not in the paper's arXiv abstract" in out["reason"]
    def offline(aid):
        raise OSError("no route")
    assert "could not reach arXiv" in apply(repo, abstract=offline)["reason"]
    assert "relation" in apply(repo, relation="nice")["reason"]
    assert "ref.arxiv_2301_00001" not in load_dag(repo).nodes


def test_dry_run_and_a_second_theorem_shares_the_node(repo):  # noqa: F811
    assert apply(repo, dry_run=True)["accepted"] and "ref.arxiv_2301_00001" not in load_dag(repo).nodes
    assert apply(repo)["accepted"]
    assert apply(repo)["outcome"] == "rejected"                  # already cites it
    other = next(i for i in load_dag(repo).nodes if i not in (TID, "ref.arxiv_2301_00001"))
    assert apply(repo, node=other, relation="better_bound")["accepted"]
    r = load_dag(repo).nodes["ref.arxiv_2301_00001"]
    assert [d["node"] for d in r.raw["depends_on"]] == [TID, other] and "better_bound" in r.tags


def test_apply_one_routes_a_reference_proposal(repo, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pr, "fetch_abstract", lambda aid: ABSTRACT)
    d = repo / "in" / TID
    d.mkdir(parents=True)
    (d / "proposal.json").write_text(json.dumps({"node": TID, "outcome": "reference", "reason": "r", "reference": REF}))
    out = pr.apply_one(repo, TID, d, echo=lambda *a: None)
    assert out["outcome"] == "reference_added", out


def test_withdrawing_the_paper_takes_its_references_along(repo):  # noqa: F811
    assert apply(repo)["accepted"]
    pid = load_dag(repo).nodes[TID].raw["paper"]["paper_id"]
    out = papers.withdraw(load_dag(repo), [{"paper_id": pid}])
    assert "ref.arxiv_2301_00001" in {r["node"] for r in out["removed"]}, out
    assert "ref.arxiv_2301_00001" not in load_dag(repo).nodes
