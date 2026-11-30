"""A formalization may define the words the vetted vocabulary lacks; the vocabulary check accepts them, lists them,
and grants no faithfulness, so the theorem can be worked on before a person vets its definitions."""
from __future__ import annotations

from types import SimpleNamespace

import checks.vocabulary.vetted_constants as vc
from dagtool import proposals as pr

NS = "MBQC.Papers.Paper_p.T_t"


def fake(type_consts, variant_of=None):
    nodes = {"def.pattern": SimpleNamespace(kind="definition", lean_names=["MBQC.Defs.Pattern"], lean_decl=None),
             "paper.p.t": SimpleNamespace(id="paper.p.t", kind="theorem", lean_names=[f"{NS}.thm"], lean_decl=f"{NS}.thm")}
    edges = []
    node = nodes["paper.p.t"]
    if variant_of:
        node = SimpleNamespace(id="paper.p.t_tighter1", kind="theorem", lean_names=["MBQC.Papers.Paper_p.T_t_tighter1.thm"],
                               lean_decl="MBQC.Papers.Paper_p.T_t_tighter1.thm")
        nodes[node.id] = node
        edges = [SimpleNamespace(src="paper.p.t", dst=node.id, kind="variant_of")]
    ctx = SimpleNamespace(dag=SimpleNamespace(nodes=nodes, edges=edges), cache={})
    info = {node.lean_decl: {"type_consts": [{"name": n, "module": m} for n, m in type_consts]}}
    return node, ctx, info


def run(monkeypatch, consts, params, variant_of=None):
    node, ctx, info = fake(consts, variant_of)
    monkeypatch.setattr(vc, "inspect", lambda ctx: info)
    return vc.run(node, params, ctx)


def test_vetted_only_passes_and_grants(monkeypatch):
    r = run(monkeypatch, [("Nat.add", "Init.Prelude"), ("MBQC.Defs.Pattern.N", "MBQC.Defs")], {"own_definitions": True})
    assert r.outcome == "pass" and r.evidence["own"] == [] and r.evidence["vetted_nodes"] == {"def.pattern": ["MBQC.Defs.Pattern.N"]}


def test_own_definitions_pass_listed_only_when_allowed(monkeypatch):
    consts = [("MBQC.Defs.Pattern.N", "MBQC.Defs"), (f"{NS}.Hamiltonian", "MBQC.Papers"), (f"{NS}.trotterError", "MBQC.Papers")]
    strict = run(monkeypatch, consts, {})
    assert strict.outcome == "fail" and "Hamiltonian" in strict.summary
    r = run(monkeypatch, consts, {"own_definitions": True})
    assert r.outcome == "pass" and r.evidence["own"] == [f"{NS}.Hamiltonian", f"{NS}.trotterError"]
    assert "faithfulness not tested" in r.summary and "Hamiltonian" in r.summary


def test_other_unvetted_words_still_fail(monkeypatch):
    r = run(monkeypatch, [(f"{NS}.Hamiltonian", "MBQC.Papers"), ("Mathlib.Foo.bar", "Mathlib.Foo")], {"own_definitions": True})
    assert r.outcome == "fail" and r.evidence["unvetted"] == ["Mathlib.Foo.bar"]


def test_a_variant_may_use_its_originals_definitions(monkeypatch):
    r = run(monkeypatch, [(f"{NS}.Hamiltonian", "MBQC.Papers")], {"own_definitions": True}, variant_of="paper.p.t")
    assert r.outcome == "pass" and r.evidence["own"] == [f"{NS}.Hamiltonian"]


def test_proposals_declare_their_own_definitions():
    node = SimpleNamespace(id="paper.p.t")
    dag = SimpleNamespace(nodes={"paper.p.t": node})
    base = {"node": "paper.p.t", "outcome": "formalized", "lean_decl": f"{NS}.thm"}
    ok = dict(base, own_definitions=[{"name": f"{NS}.Hamiltonian", "meaning": "the Ising chain Hamiltonian of Eq. (1)"}])
    assert pr.validate_proposal(dag, node, ok, NS) == []
    assert pr.own_definitions(ok) == [{"name": f"{NS}.Hamiltonian", "meaning": "the Ising chain Hamiltonian of Eq. (1)"}]
    for bad in ([{"name": "Other.H", "meaning": "outside the namespace"}], [{"name": f"{NS}.H"}], "H",
                [{"name": f"{NS}.H", "meaning": "x" * 2000}], [{"name": f"{NS}.H", "meaning": "ok here", "extra": 1}]):
        assert pr.validate_proposal(dag, node, dict(base, own_definitions=bad), NS), bad
    assert pr.OWN_DEFINITIONS["allowed"] is True


def test_a_single_theorem_brief_carries_the_lean_it_builds_on():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    src = pr.lean_sources(root)
    assert "lean/MBQC/Defs/Pattern.lean" in src and "structure Pattern" in src["lean/MBQC/Defs/Pattern.lean"]
    assert sum(map(len, src.values())) <= pr.LEAN_SOURCE_CAP
    assert not any(p.startswith("lean/MBQC/Papers/") for p in src)
