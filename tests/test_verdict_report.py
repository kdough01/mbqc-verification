"""dagtool verdict-report: the report the verifier sends back. Verdicts come from evidence only, the witness comes
from the check that refuted, and resources are measured against the naive Graphix baseline."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from dagtool.model import load_dag
from dagtool.status import compute
from dagtool.verdict_report import VERDICTS, _decide, build, compact

from test_proofs import REPO
from test_proposals import TID, repo, submit, tree  # noqa: F401


@pytest.fixture(scope="module")
def dag():
    return load_dag(REPO)


@pytest.fixture(scope="module")
def status(dag):
    return compute(dag)


def first(status, truth):
    ids = sorted(i for i, s in status.items() if s.display_truth == truth and not s.stale)
    if not ids:
        pytest.skip(f"no fresh {truth} node in this checkout")
    return ids[0]


def row(kind, outcome, grants, name=None, payload=None):
    return {"name": name or kind, "test": f"{kind}/x", "kind": kind, "outcome": outcome, "grants": grants,
            "summary": f"{kind} {outcome}", "payload": payload}


def test_decide_orders_refuted_proved_and_delta():
    assert _decide([row("lean", "pass", "proved"), row("refuter", "fail", "refuted")])[0] == "refuted"
    assert _decide([row("lean", "pass", "proved"), row("scaling", "pass", "empirical")])[0] == "proved"
    assert _decide([row("smt", "pass", "bounded")])[0] == "proved"
    assert _decide([row("smt", "pass", "empirical")])[0] == "true_within_delta"
    assert _decide([row("smt", "skip", None)])[0] == "inconclusive"
    assert _decide([row("vocabulary", "pass", "tested")])[0] == "inconclusive"      # faithfulness is not truth
    assert _decide([row("lean", "pass", "proved")], accepted=False, why_not="rejected: x")[:2] == \
        ("inconclusive", "rejected: x")


def test_reports_from_the_dag(dag, status):
    for truth, verdict in (("proved", "proved"), ("refuted", "refuted"), ("conjecture", "inconclusive")):
        rep = build(dag, first(status, truth))
        assert rep["verdict"] == verdict, (truth, rep["reason"])
        assert rep["format"] == "mbqc-verifier-report/1" and rep["source"] == "dag"
        assert rep["statement_hash"] and rep["verifier"]["repo"] == "kdough01/mbqc-verification"
    rep = build(dag, first(status, "refuted"))
    assert rep["decided_by"] and all(r["grants"] == "refuted" for r in rep["decided_by"])


def test_a_refuted_node_carries_its_counterexample(dag, status):
    ids = [i for i, s in status.items() if s.display_truth == "refuted"
           and any(e.kind == "refuter" and e.grants == "refuted" and e.fresh for e in s.evidence)]
    if not ids:
        pytest.skip("no refuter evidence in this checkout")
    rep = build(dag, sorted(ids)[0])
    assert rep["witness"] and rep["minimized_counterexample"]


def test_feedback_reports_what_the_proposal_would_record(dag):
    tid = sorted(dag.nodes)[0]
    fb = {"outcome": "rejected", "accepted": False, "reason": "checks did not pass: small: fails at {'n': 3}",
          "checks": [{"name": "lean", "test": "lean/proof", "kind": "lean", "outcome": "pass", "grants": "proved",
                      "summary": "ok", "origin": "verifier"},
                     {"name": "small", "test": "finite/exhaustive", "kind": "finite", "outcome": "fail",
                      "grants": "refuted", "summary": "fails at {'n': 3}", "origin": "proposal",
                      "payload": {"counterexample": {"n": 3}}}]}
    rep = build(dag, tid, feedback=fb)
    assert rep["verdict"] == "refuted" and rep["witness"] == {"n": 3} and rep["faithfulness"] == "unreviewed"
    rep = build(dag, tid, feedback={"outcome": "unproved", "accepted": True, "reason": "no proof yet"})
    assert rep["verdict"] == "inconclusive" and "unproved" in rep["reason"]
    rep = build(dag, tid, feedback={"outcome": "formalized", "accepted": True, "checks": fb["checks"][:1]})
    assert rep["verdict"] == "proved"


QASM = """OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
h q[0];
cx q[0],q[1];
rz(0.3) q[1];
cx q[1],q[2];
h q[2];
"""


def test_resources_against_the_naive_baseline(dag, tmp_path):
    (tmp_path / "c.qasm").write_text(QASM)
    tid = sorted(dag.nodes)[0]
    rep = build(dag, tid, circuit=tmp_path / "c.qasm", compiler="graphix_opt")
    assert rep["baseline_compiler"] == "graphix" and rep["compiler"] == "graphix_opt"
    base, got = rep["baseline_resources"], rep["resources"]
    assert got["N"] < base["N"] and rep["reduction"]["N"] == pytest.approx(1 - got["N"] / base["N"], abs=1e-6)
    assert rep["fidelity"] == pytest.approx(1.0, abs=1e-8)
    same = build(dag, tid, circuit=tmp_path / "c.qasm")          # the baseline against itself
    assert all(v == 0 for v in same["reduction"].values())


def test_compact_keeps_only_the_witness_fields():
    assert compact({"witness": {"x": 1}, "boxes": 9, "near_misses": list(range(9))}) == \
        {"witness": {"x": 1}, "near_misses": [0, 1, 2, 3, 4]}


def test_cli_prints_json_and_writes_nothing(tmp_path, status):
    nid = first(status, "proved")
    p = subprocess.run([sys.executable, "-m", "dagtool", "--root", str(REPO), "verdict-report", nid],
                       capture_output=True, text=True, cwd=REPO)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["verdict"] in VERDICTS
    bad = subprocess.run([sys.executable, "-m", "dagtool", "--root", str(REPO), "verdict-report", "no.such.node"],
                         capture_output=True, text=True, cwd=REPO)
    assert bad.returncode == 2 and "unknown node" in bad.stderr


def test_proposal_feedback_carries_the_counterexample_into_the_report(repo, monkeypatch):  # noqa: F811
    """End to end without a Lean toolchain: the Lean compile is stubbed; a proposed smt check that finds a
    confirmed counterexample makes the feedback carry it, and the report from that feedback says refuted."""
    from dagtool import proposals as pr
    monkeypatch.setattr(pr, "lean_check", lambda root, f: (True, "stubbed"))
    false_claim = """def neg(m, n):
    return [n * n - 10 * n - 5]

def claim(n):
    return n * n <= 10 * n + 5
"""
    suite = {"claim_type": "count_formula", "checks": [
        {"test": "smt/delta_sat", "name": "box", "rationale": "the bound for every n up to 400",
         "params": {"negation": "checks.py:neg", "confirm": "checks.py:claim", "box": {"n": {"integers": [2, 400]}}}}]}
    inbox = submit(repo, suite=suite, checks=false_claim)
    before = tree(repo)
    fb = pr.feedback(repo, inbox / TID)
    assert tree(repo) == before                                   # a dry run changes nothing
    box = next(c for c in fb["checks"] if c["name"] == "box")
    assert box["grants"] == "refuted" and box["payload"]["minimized_counterexample"] == {"n": 11}
    rep = build(load_dag(repo), TID, feedback=fb)
    assert rep["verdict"] == "refuted" and rep["tool"] == "smt/delta_sat"
    assert rep["minimized_counterexample"] == {"n": 11} and rep["violation_margin"] > 0
