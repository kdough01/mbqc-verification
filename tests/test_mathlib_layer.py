"""Mathlib and the pattern semantics: pinned to the toolchain, importable by proposals, trusted as general
mathematics by the vocabulary check, while quantum notions still come from vetted nodes."""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import yaml

import checks.vocabulary.vetted_constants as vc
from dagtool import proposals as pr
from dagtool.model import load_dag

ROOT = Path(__file__).resolve().parents[1]


def test_mathlib_is_pinned_to_the_toolchain():
    toolchain = (ROOT / "lean/lean-toolchain").read_text().strip().split(":")[-1]
    lakefile = (ROOT / "lean/lakefile.lean").read_text()
    pin = re.search(r'require mathlib from git "https://github.com/leanprover-community/mathlib4" @ "([^"]+)"', lakefile)
    assert pin and pin.group(1) == toolchain                                # same release: no toolchain drift
    manifest = json.loads((ROOT / "lean/lake-manifest.json").read_text())
    mathlib = next(p for p in manifest["packages"] if p["name"] == "mathlib")
    assert mathlib["inputRev"] == toolchain and re.fullmatch(r"[0-9a-f]{40}", mathlib["rev"])
    assert {"batteries", "aesop", "Qq"} <= {p["name"] for p in manifest["packages"]}


def test_the_semantics_is_built_and_a_vetted_node():
    assert "import MBQC.Defs.Semantics" in (ROOT / "lean/MBQC.lean").read_text()
    text = (ROOT / "lean/MBQC/Defs/Semantics.lean").read_text()
    for name in ("def branch", "def Implements", "def Deterministic", "def IsIsometry", "def successProb",
                 "def JPatternImplements", "namespace MBQC.Semantics"):
        assert name in text
    assert "axiom" not in re.sub(r"/-.*?-/|--[^\n]*", "", text, flags=re.S)  # stated, never assumed
    node = load_dag(ROOT).nodes["def.pattern_semantics"]
    assert node.kind == "definition" and node.lean_names == ["MBQC.Semantics"]


def test_proposals_may_import_mathlib_but_not_papers():
    ok = "import Mathlib.Analysis.Normed.Group.Basic\nimport MBQC.Defs.Semantics\nnamespace X\nend X\n"
    assert pr.scan_lean(ok) == []
    assert pr.scan_lean("import MBQC.Papers.Paper_p.T_t\n")
    assert pr.scan_lean("import Lean.Elab.Command\n")
    policy = yaml.safe_load((ROOT / "dag/suites/policy.yaml").read_text())
    assert tuple(policy["lean_imports"]) == pr.LEAN_IMPORT_ROOTS            # the scanner follows the policy


def test_mathlib_constants_are_vocabulary_quantum_words_are_not(monkeypatch):
    node = SimpleNamespace(id="paper.p.t", kind="theorem", lean_decl="MBQC.Papers.P.T.thm", lean_names=["MBQC.Papers.P.T.thm"])
    nodes = {"def.pattern_semantics": SimpleNamespace(kind="definition", lean_names=["MBQC.Semantics"], lean_decl=None),
             "paper.p.t": node}
    ctx = SimpleNamespace(root=ROOT, dag=SimpleNamespace(nodes=nodes, edges=[], root=ROOT), cache={})

    def run(consts):
        monkeypatch.setattr(vc, "inspect", lambda c: {node.lean_decl: {"type_consts": [
            {"name": n, "module": m} for n, m in consts]}})
        return vc.run(node, {"own_definitions": True}, ctx)
    r = run([("Real.pi", "Mathlib.Analysis.SpecialFunctions.Trigonometric.Basic"), ("Matrix", "Mathlib.Data.Matrix.Defs"),
             ("MBQC.Semantics.Implements", "MBQC.Defs.Semantics"), ("Nat.add", "Init.Prelude")])
    assert r.outcome == "pass" and r.evidence["vetted_nodes"] == {"def.pattern_semantics": ["MBQC.Semantics.Implements"]}
    r = run([("QuantumInfo.TrDistance", "QuantumInfo.Finite.Distance")])          # an untrusted library
    assert r.outcome == "fail"
    assert vc.trusted_modules(ctx) == ("Init", "Mathlib", "Batteries")


def test_the_brief_names_the_libraries():
    dag = load_dag(ROOT)
    theorem = next(iter(pr.open_theorems(dag)), None)
    if theorem is None:
        return
    d = pr.describe(dag, theorem, sources=True)
    assert "Mathlib" in d["lean_libraries"] and "MBQC.Defs.Semantics" in d["lean_libraries"]
    assert "lean/MBQC/Defs/Semantics.lean" in d["lean_sources"]
