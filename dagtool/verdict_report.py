"""
verdict_report.py — the report the verifier sends back after a run: one JSON object per theorem, nothing written.

The verifier never records anything outside its own evidence. Whoever asked for a verification (a dashboard ticket,
a person) gets this report and decides what to do with it; the Thrust 2 dashboard's recorder files it in the
true or false theorem bank. Every field is computed here, from the DAG's evidence or from a proposal's feedback:
a caller can choose what to verify, never what the answer is.

    verdict     proved             a Lean proof, or a decision over a stated finite domain or box (truth proved,
                                   proved_modulo or bounded; `domain` and `frontier` say on what and given what)
                true_within_delta  evidence without a proof: simulation, scaling, a pinned tool, or a δ-sat search
                                   that found only near misses (truth empirical)
                refuted            a check refuted it; `decided_by` names the checks and `witness`,
                                   `violation_margin` and `minimized_counterexample` say where
                inconclusive       anything else (no evidence, stale evidence, a proposal the verifier did not
                                   accept, a search that ran out of budget); `reason` says which

`resources` and `baseline_resources` are present when a circuit is given: the counts of the compiled pattern
(vertices N, CZ edges E, measurements M, peak space) with the requested compiler, and with the naive gate-by-gate
Graphix compiler (`graphix`, unoptimized), the baseline every improvement is measured against. `reduction` is
1 - resources / baseline per count; `fidelity` is the worst overlap between the pattern and its circuit on sampled
inputs, when the pattern is small enough to simulate.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from checks._kinds import CHECK_KINDS, TRUTH_RANK

from .model import Dag

FORMAT = "mbqc-verifier-report/1"
VERDICTS = ("proved", "true_within_delta", "refuted", "inconclusive")
PROVED = ("proved", "proved_modulo", "bounded")
BASELINE = "graphix"
WITNESS_KEYS = ("witness", "violation_margin", "minimized_counterexample", "minimized_margin", "counterexample",
                "delta", "answer", "near_misses", "own")
FIDELITY_MAX_QUBITS = 10


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compact(evidence: dict | None) -> dict:
    """The part of a check's evidence a report carries: where it failed, and with what margin."""
    ev = evidence or {}
    out = {k: ev[k] for k in WITNESS_KEYS if k in ev}
    if isinstance(out.get("near_misses"), list):
        out["near_misses"] = out["near_misses"][:5]
    return json.loads(json.dumps(out, default=str))


def _check_row(name, test, kind, outcome, grants, summary, domain=None, origin=None, versions=None, payload=None):
    return {k: v for k, v in {"name": name, "test": test, "kind": kind, "outcome": outcome, "grants": grants,
                              "domain": domain, "summary": summary, "origin": origin, "versions": versions,
                              "payload": payload or None}.items() if v is not None}


def _decide(rows: list[dict], *, accepted: bool = True, why_not: str = "") -> tuple[str, str, list[dict]]:
    """(verdict, reason, deciding rows) from the truth checks' results."""
    truth = [r for r in rows if CHECK_KINDS.get(r["kind"]) and CHECK_KINDS[r["kind"]].question == "truth"]
    refuters = [r for r in truth if r.get("grants") == "refuted"]
    if refuters:
        return "refuted", "; ".join(f"{r['name']}: {r['summary']}" for r in refuters)[:1500], refuters
    if not accepted:
        return "inconclusive", why_not or "the verifier did not accept the proposal", []
    passed = [r for r in truth if r["outcome"] == "pass" and r.get("grants") and r["grants"] != "refuted"]
    if not passed:
        skips = [r for r in truth if r["outcome"] == "skip"]
        return "inconclusive", ("; ".join(f"{r['name']}: {r['summary']}" for r in skips)[:1500]
                                or "no truth check has passed yet"), skips
    best = max(TRUTH_RANK.get(r["grants"], -1) for r in passed)
    top = [r for r in passed if TRUTH_RANK.get(r["grants"], -1) == best]
    level = top[0]["grants"]
    if level in PROVED:
        return "proved", f"{level} by " + ", ".join(r["name"] for r in top), top
    if level == "empirical":
        return "true_within_delta", "evidence without a proof: " + ", ".join(r["name"] for r in top), top
    return "inconclusive", f"best evidence is {level} (not checked here)", top


def from_dag(dag: Dag, node_id: str) -> dict:
    """The verdict on a node as its committed evidence stands."""
    from .status import compute
    st = compute(dag)
    s = st[node_id]
    rows = [_check_row(e.name, e.record.get("test") or e.kind, e.kind, e.outcome, e.grants, e.summary, e.domain,
                       versions=(e.record.get("provenance") or {}).get("versions"),
                       payload=compact((e.record.get("result") or {}).get("evidence")))
            for e in s.evidence]
    for r, e in zip(rows, s.evidence):
        r["fresh"] = e.fresh
    fresh = [r for r in rows if r["fresh"]]
    verdict, reason, deciding = _decide(fresh)
    if verdict != "refuted":
        if s.broken:
            verdict, reason, deciding = "inconclusive", "it relies on a claim that was refuted", []
        elif s.stale:
            verdict, reason = "inconclusive", "its evidence is stale: re-run the checks"
        elif verdict in ("proved", "true_within_delta") and TRUTH_RANK.get(s.eff_truth, -1) < TRUTH_RANK["empirical"]:
            verdict, reason = "inconclusive", (f"its own checks pass ({s.own_truth}), but a claim it uses is "
                                               f"{s.eff_truth}")
    return {"source": "dag", "truth": s.display_truth, "own_truth": s.own_truth, "domain": s.own_domain,
            "frontier": s.frontier, "faithfulness": s.eff_faith, "statement_hash": s.statement_hash,
            "own_definitions": dag.nodes[node_id].raw.get("own_definitions") or [],
            "verdict": verdict, "reason": reason, "decided_by": deciding, "checks": rows}


def from_feedback(dag: Dag, node_id: str, fb: dict) -> dict:
    """The verdict in a proposal's feedback (dagtool feedback --proposal): what would be recorded if it were applied."""
    rows = [_check_row(c.get("name"), c.get("test") or c.get("kind"), c.get("kind"), c.get("outcome"), c.get("grants"),
                       c.get("summary", ""), origin=c.get("origin"), payload=c.get("payload"))
            for c in fb.get("checks") or []]
    accepted = bool(fb.get("accepted")) and fb.get("outcome") in ("formalized", "proof_added", "bound_recorded", "improved")
    why = f"{fb.get('outcome')}: {fb.get('reason') or ''}".strip(": ")
    verdict, reason, deciding = _decide(rows, accepted=accepted, why_not=why)
    from .status import compute
    s = compute(dag).get(node_id)
    return {"source": "proposal", "proposal_outcome": fb.get("outcome"), "truth": None, "domain": None,
            "frontier": [], "faithfulness": "unreviewed", "statement_hash": s.statement_hash if s else None,
            "own_definitions": [{"name": n, "meaning": ""} for c in fb.get("checks") or [] if c.get("kind") == "vocabulary"
                                for n in ((c.get("payload") or {}).get("own") or [])],
            "verdict": verdict, "reason": reason, "decided_by": deciding, "checks": rows}


def resources(circuit: Path, compiler: str, fidelity: bool = True) -> dict:
    """Counts of the circuit compiled with `compiler` and with the naive baseline, their ratio, and the fidelity."""
    from qiskit import QuantumCircuit, qasm2

    from mbqc_verify.compilers import get
    text = Path(circuit).read_text(encoding="utf-8")
    qc = qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS) if "OPENQASM 2" in text \
        else QuantumCircuit.from_qasm_str(text)
    comp, base = get(compiler), get(BASELINE)
    if comp.env != "main":
        raise ValueError(f"{compiler} runs in its own environment ({comp.env}); record its counts there")
    got, ref = comp.counts(qc).as_dict(), base.counts(qc).as_dict()
    keys = [k for k in ("N", "E", "M", "space") if got.get(k) is not None and ref.get(k)]
    out = {"circuit": {"qubits": qc.num_qubits, "gates": qc.size(), "depth": qc.depth()},
           "compiler": compiler, "compiler_label": comp.label, "resources": got,
           "baseline_compiler": BASELINE, "baseline_label": base.label, "baseline_resources": ref,
           "reduction": {k: round(1 - got[k] / ref[k], 6) for k in keys}, "fidelity": None}
    if fidelity and compiler in ("graphix", "graphix_opt") and qc.num_qubits <= FIDELITY_MAX_QUBITS:
        from mbqc_verify.compilers.graphix import qiskit_to_pattern, verify
        out["fidelity"] = float(verify(qc, qiskit_to_pattern(qc, optimize=compiler == "graphix_opt")))
    elif fidelity:
        out["fidelity_note"] = (f"not simulated: {compiler} patterns are not simulated here" if compiler not in
                                ("graphix", "graphix_opt") else f"not simulated: more than {FIDELITY_MAX_QUBITS} qubits")
    return out


def build(dag: Dag, node_id: str, feedback: dict | None = None, circuit: Path | None = None,
          compiler: str | None = None, fidelity: bool = True) -> dict:
    node = dag.nodes.get(node_id)
    variant = feedback is not None and node is None and feedback.get("variant_of") in dag.nodes
    if node is None and not variant:
        raise KeyError(f"unknown node {node_id}")
    from .evidence import git_commit
    body = from_feedback(dag, node_id, feedback) if feedback is not None else from_dag(dag, node_id)
    if variant:      # a tighten proposal's new node exists only inside its dry run
        orig = dag.nodes[feedback["variant_of"]]
        title, kind, statement = feedback.get("title") or node_id, "theorem", feedback.get("statement") or ""
        paper = {**(orig.raw.get("paper") or {}), "theorem_id": node_id}
    else:
        title, kind, statement, paper = node.title, node.kind, node.statement.strip(), node.raw.get("paper")
    rep = {"format": FORMAT, "theorem_id": node_id, "title": title, "kind": kind,
           "statement": statement, "paper": paper, "variant_of": feedback.get("variant_of") if feedback else None,
           "verifier": {"repo": "kdough01/mbqc-verification", **git_commit(dag.root)}, "generated": now(), **body}
    top = body["decided_by"][0] if body["decided_by"] else None
    rep["tool"] = top["test"] if top else None
    rep["tool_version"] = top.get("versions") if top else None
    payload = next((r["payload"] for r in body["decided_by"] if r.get("payload")), {})
    rep["delta"] = payload.get("delta")
    rep["witness"] = payload.get("witness") or payload.get("counterexample")
    rep["violation_margin"] = payload.get("violation_margin")
    rep["minimized_counterexample"] = payload.get("minimized_counterexample") or payload.get("counterexample")
    rep.update({"resources": None, "baseline_resources": None, "reduction": None, "fidelity": None})
    bound = (feedback or {}).get("bound") if feedback is not None else (node.raw.get("bound") if node else None)
    if isinstance(bound, dict):      # a bound record, or an improvement with its gain over the bound it improves
        rep["bound"] = {k: bound[k] for k in ("quantity", "direction", "expression", "domain", "improves", "gain", "root")
                        if k in bound}
    if circuit is not None:
        rep.update(resources(Path(circuit), compiler or BASELINE, fidelity=fidelity))
    assert rep["verdict"] in VERDICTS
    return rep
