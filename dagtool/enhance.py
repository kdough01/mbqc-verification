"""
enhance.py — score an enhancement proposal: a cheaper construction of a theorem's computation.

    dagtool enhance-targets [--json] [--node ID] [--target NAME]   targets, their reference circuits and the toolbox
    dagtool enhance-feedback --target NAME --candidate DIR [--metric N|E|M|space] [--out FILE]

A target (dag/enhance/targets.yaml) names a DAG node and the reference circuit its construction implements. An
enhancement proposal is a directory with

    candidate.qasm    an OpenQASM 2 circuit on the same qubits as the reference
    enhance.json      {"target", "compiler", "passes": [{"name", "params"}], "plugin": null | NAME, "notes"}

The verifier runs the chosen plug-in and passes (dag/enhance/toolbox.yaml) on the candidate, checks that the result
still implements the reference (the whole unitary up to global phase when it has at most `max_qubits_unitary`
qubits, otherwise `states` seeded random input states), compiles it with the chosen compiler, checks the compiled
pattern against the circuit when it can be simulated, and counts its resources. The baseline is the naive
gate-by-gate Graphix compilation of the reference. The result is a verifier report (verdict_report.FORMAT) with
`source: "enhancement"`:

    true_within_delta   the construction implements the reference within δ; `enhancement` holds the metric, its
                        value, the baseline's, the tools used and the candidate itself
    refuted             it does not (or the proposal broke a rule): the construction is wrong, not the theorem.
                        Recorders do not file this as a verdict on the theorem; they keep the last good version.

Nothing is written.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import yaml

from .model import Dag

METRICS = ("N", "E", "M", "space")
ENHANCE_FILES = ("candidate.qasm", "enhance.json")


def load(root: Path) -> tuple[list[dict], dict]:
    base = root / "dag" / "enhance"
    targets = yaml.safe_load((base / "targets.yaml").read_text(encoding="utf-8"))["targets"]
    toolbox = yaml.safe_load((base / "toolbox.yaml").read_text(encoding="utf-8"))
    return targets, toolbox


def target(root: Path, name: str) -> dict:
    targets, _ = load(root)
    for t in targets:
        if t["name"] == name:
            return t
    raise KeyError(f"unknown enhancement target {name!r}; known: {', '.join(t['name'] for t in targets)}")


# ------------------------------------------------------------------ circuits

def reference_circuit(root: Path, t: dict):
    from qiskit import QuantumCircuit
    ref = t["reference"]
    if "qasm" in ref:
        return parse_qasm((root / ref["qasm"]).read_text(encoding="utf-8"))
    h = ref["hamsim"]
    from mbqc_verify.hamsim.circuits import IsingChain, trotter_circuit
    if h["method"] != "trotter2":
        raise ValueError("hamsim references are trotter2 instances (QSVT/GQSP need post-selection)")
    hc = trotter_circuit(IsingChain.random(h["n"], seed=h.get("seed", h["n"])), h.get("t", 1.0), h["r"], order=2)
    qc = hc.circuit if hasattr(hc, "circuit") else hc
    assert isinstance(qc, QuantumCircuit)
    return qc


def parse_qasm(text: str):
    from qiskit import qasm2
    qc = qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    if qc.num_clbits:
        qc = qc.remove_final_measurements(inplace=False)
    return qc


def to_qasm(qc) -> str:
    from qiskit import qasm2, transpile
    try:
        return qasm2.dumps(qc)
    except Exception:  # noqa: BLE001 - gates OpenQASM 2 cannot name: write them in a basis it can
        return qasm2.dumps(transpile(qc, basis_gates=["rz", "sx", "x", "cx"], optimization_level=0))


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def equivalence(ref, cand, limits: dict, seed: int = 0) -> dict:
    """How far `cand` is from implementing `ref` (up to global phase): 0 means the same operation."""
    from qiskit.quantum_info import Operator, Statevector, random_statevector
    if ref.num_qubits != cand.num_qubits:
        return {"method": "width", "distance": 1.0, "note": f"the candidate acts on {cand.num_qubits} qubits, the "
                                                            f"reference on {ref.num_qubits}"}
    n = ref.num_qubits
    if n <= limits["max_qubits_unitary"]:
        u, v = Operator(ref).data, Operator(cand).data
        overlap = abs(np.trace(u.conj().T @ v)) / (2 ** n)
        return {"method": "unitary", "distance": float(max(0.0, 1 - overlap)), "overlap": float(overlap)}
    if n <= limits["max_qubits_states"]:
        worst = 1.0
        for k in range(int(limits["states"])):
            psi = random_statevector(2 ** n, seed=seed + k)
            a, b = psi.evolve(ref), psi.evolve(cand)
            worst = min(worst, float(abs(np.vdot(a.data, b.data))))
        return {"method": f"{limits['states']} random input states", "distance": float(1 - worst), "overlap": worst}
    return {"method": "too large", "distance": None, "note": f"{n} qubits: above max_qubits_states"}


def run_passes(qc, passes: list[dict], toolbox: dict):
    from qiskit import transpile
    from qiskit.circuit.library import CXGate, CZGate, HGate, XGate, YGate, ZGate
    from qiskit.transpiler import PassManager
    from qiskit.transpiler import passes as P
    for p in passes:
        name, params = p["name"], p.get("params") or {}
        if name == "transpile":
            qc = transpile(qc, basis_gates=["rz", "sx", "x", "cx"], optimization_level=int(params.get("optimization_level", 1)),
                           seed_transpiler=int(params.get("seed", 0)))
            continue
        pm = PassManager({
            "optimize_1q": lambda: P.Optimize1qGatesDecomposition(basis=["rz", "sx", "x"]),
            "commutative_cancellation": lambda: P.CommutativeCancellation(),
            "inverse_cancellation": lambda: P.InverseCancellation([CXGate(), CZGate(), HGate(), XGate(), YGate(), ZGate()]),
            "commutative_inverse_cancellation": lambda: P.CommutativeInverseCancellation(),
            "remove_identity": lambda: P.RemoveIdentityEquivalent(),
        }[name]())
        qc = pm.run(qc)
    return qc


def check_proposal(spec: dict, toolbox: dict, t: dict) -> list[str]:
    errs = []
    if spec.get("target") not in (None, t["name"]):
        errs.append(f"enhance.json names target {spec.get('target')!r}, not {t['name']}")
    if spec.get("compiler", "graphix") not in toolbox["compilers"]:
        errs.append(f"compiler must be one of {toolbox['compilers']}")
    seen = set()
    for p in spec.get("passes") or []:
        if not isinstance(p, dict) or p.get("name") not in toolbox["passes"]:
            errs.append(f"unknown pass {p!r}; allowed: {sorted(toolbox['passes'])}")
            continue
        if p["name"] in seen:
            errs.append(f"pass {p['name']} listed twice")
        seen.add(p["name"])
        rules = toolbox["passes"][p["name"]].get("params") or {}
        for k, v in (p.get("params") or {}).items():
            r = rules.get(k)
            if r is None:
                errs.append(f"{p['name']}: unknown parameter {k}")
            elif "values" in r and v not in r["values"]:
                errs.append(f"{p['name']}.{k} must be one of {r['values']}")
            elif "integers" in r and not (isinstance(v, int) and r["integers"][0] <= v <= r["integers"][1]):
                errs.append(f"{p['name']}.{k} must be an integer in {r['integers']}")
    if spec.get("plugin") and spec["plugin"] not in (toolbox.get("plugins") or {}):
        errs.append(f"unknown plug-in {spec['plugin']!r}")
    for k in spec:
        if k not in ("target", "compiler", "passes", "plugin", "notes", "node"):
            errs.append(f"enhance.json: unknown field {k} (a proposal cannot set references, tolerances or metrics)")
    return errs


def run_plugin(name: str, toolbox: dict, qasm_text: str) -> str:
    """Run a plug-in in its own environment on the candidate; returns the circuit it writes."""
    pl = toolbox["plugins"][name]
    py = os.environ.get(pl["env"], "")
    if not pl.get("command"):
        raise ValueError(f"plug-in {name} has no adapter yet ({pl['describe']}); see dag/enhance/toolbox.yaml")
    if not py:
        raise ValueError(f"plug-in {name} needs {pl['env']} (a Python with {pl['thrust']} installed)")
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "in.qasm", Path(tmp) / "out.qasm"
        src.write_text(qasm_text, encoding="utf-8")
        cmd = [py, *pl["command"].split(), "--in", str(src), "--out", str(out)]
        env = {k: v for k, v in os.environ.items() if not any(s in k for s in ("TOKEN", "SECRET", "PASSWORD", "KEY"))}
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, env=env)
        if p.returncode or not out.exists():
            raise ValueError(f"plug-in {name} failed: {(p.stdout + p.stderr)[-800:]}")
        return out.read_text(encoding="utf-8")


def counts(qc, compiler: str) -> dict:
    from mbqc_verify.compilers import get
    return get(compiler).counts(qc).as_dict()


# ------------------------------------------------------------------ the report

def describe(dag: Dag, t: dict, root: Path) -> dict:
    """What an enhancement proposal for this target needs: the reference, the baseline, the toolbox, the format."""
    from .status import compute
    _, toolbox = load(root)
    ref = reference_circuit(root, t)
    st = compute(dag).get(t["node"])
    node = dag.nodes.get(t["node"])
    base = counts(ref, "graphix")
    return {
        "target": t["name"], "node": t["node"], "title": node.title if node else None,
        "statement": node.statement.strip() if node else None, "truth": st.display_truth if st else None,
        "claim_type": t.get("claim_type"), "metric": t.get("metric", "N"),
        "reference_qasm": to_qasm(ref), "reference": t["reference"],
        "qubits": ref.num_qubits, "baseline_compiler": "graphix", "baseline_resources": base,
        "toolbox": toolbox,
        "proposal_format": {
            "files": {"candidate.qasm": "OpenQASM 2, same qubits as the reference, implementing it up to global phase",
                      "enhance.json": {"target": t["name"], "compiler": toolbox["compilers"],
                                       "passes": [{"name": "<a pass in toolbox.passes>", "params": {}}],
                                       "plugin": "null or a plug-in in toolbox.plugins", "notes": "text"}},
            "rules": ["the verifier checks equivalence to the reference and counts resources; the proposal cannot "
                      "set the reference, the tolerance or the metric",
                      "each pass at most once, applied in the listed order, after the plug-in"]},
    }


def feedback(dag: Dag, root: Path, name: str, cand_dir: Path, metric: str | None = None) -> dict:
    from .evidence import git_commit
    from .verdict_report import FORMAT, now
    t = target(root, name)
    targets, toolbox = load(root)
    limits = toolbox["limits"]
    metric = metric or t.get("metric", "N")
    if metric not in METRICS:
        raise ValueError(f"metric must be one of {METRICS}")
    node = dag.nodes.get(t["node"])
    rep = {"format": FORMAT, "theorem_id": t["node"], "title": node.title if node else None,
           "kind": node.kind if node else None, "statement": node.statement.strip() if node else None,
           "paper": node.raw.get("paper") if node else None,
           "verifier": {"repo": "kdough01/mbqc-verification", **git_commit(root)}, "generated": now(),
           "source": "enhancement", "truth": None, "domain": None, "frontier": [], "faithfulness": None,
           "statement_hash": None, "decided_by": [], "checks": [], "delta": limits["delta"],
           "witness": None, "violation_margin": None, "minimized_counterexample": None, "tool": "enhance-feedback",
           "tool_version": None}

    def done(verdict: str, reason: str, **extra) -> dict:
        rep.update(verdict=verdict, reason=reason)
        rep["enhancement"] = {"target": name, "metric": metric, **rep.get("enhancement", {}), **extra}
        return rep

    try:
        spec = json.loads((cand_dir / "enhance.json").read_text(encoding="utf-8"))
        text = (cand_dir / "candidate.qasm").read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        return done("refuted", f"the proposal is incomplete: {e}", resources=None)
    errs = check_proposal(spec, toolbox, t) if isinstance(spec, dict) else ["enhance.json must be an object"]
    if errs:
        return done("refuted", "the proposal breaks the toolbox rules: " + "; ".join(errs))
    compiler = spec.get("compiler", "graphix")
    rep["enhancement"] = {"compiler": compiler, "passes": spec.get("passes") or [], "plugin": spec.get("plugin"),
                          "candidate_fingerprint": fingerprint(text), "candidate_qasm": text[:200_000]}
    ref = reference_circuit(root, t)
    try:
        if spec.get("plugin"):
            text = run_plugin(spec["plugin"], toolbox, text)
        cand = parse_qasm(text)
        if cand.size() > limits["max_gates"]:
            return done("refuted", f"the candidate has {cand.size()} gates, above the limit {limits['max_gates']}")
        cand = run_passes(cand, spec.get("passes") or [], toolbox)
    except Exception as e:  # noqa: BLE001 - a candidate that cannot be read or transformed is not a construction
        return done("refuted", f"the candidate could not be processed: {str(e)[:500]}")
    eq = equivalence(ref, cand, limits)
    rep["enhancement"]["equivalence"] = eq
    rep["enhancement"]["final_qasm"] = to_qasm(cand)[:200_000]
    if eq["distance"] is None:
        return done("inconclusive", f"equivalence not checked: {eq['note']}")
    check = {"name": "equivalence", "test": "enhance/equivalence", "kind": "translation",
             "outcome": "pass" if eq["distance"] <= limits["delta"] else "fail",
             "grants": "empirical" if eq["distance"] <= limits["delta"] else "refuted",
             "summary": f"{eq['method']}: 1 - overlap = {eq['distance']:.3g} (δ = {limits['delta']:g})"}
    rep["checks"] = [check]
    if check["outcome"] == "fail":
        rep["decided_by"] = [check]
        rep["violation_margin"] = eq["distance"]
        return done("refuted", "the candidate does not implement the reference: " + check["summary"])
    got, base = counts(cand, compiler), counts(ref, "graphix")
    from mbqc_verify.compilers import get
    keys = [k for k in METRICS if got.get(k) is not None and base.get(k)]
    rep.update(resources=got, baseline_resources=base, compiler=compiler, compiler_label=get(compiler).label,
               baseline_compiler="graphix", baseline_label=get("graphix").label,
               reduction={k: round(1 - got[k] / base[k], 6) for k in keys}, fidelity=None,
               circuit={"qubits": cand.num_qubits, "gates": cand.size(), "depth": cand.depth()})
    if compiler in ("graphix", "graphix_opt") and cand.num_qubits <= 10:
        from mbqc_verify.compilers.graphix import qiskit_to_pattern, verify
        try:
            rep["fidelity"] = float(verify(cand, qiskit_to_pattern(cand, optimize=compiler == "graphix_opt")))
        except AssertionError as e:
            pat = {"name": "pattern", "test": "translation/graphix_pattern", "kind": "translation", "outcome": "fail",
                   "grants": "refuted", "summary": f"the compiled pattern differs from the candidate circuit: {e}"}
            rep["checks"].append(pat)
            rep["decided_by"] = [pat]
            return done("refuted", pat["summary"], value=got.get(metric), baseline=base.get(metric))
        rep["checks"].append({"name": "pattern", "test": "translation/graphix_pattern", "kind": "translation",
                              "outcome": "pass", "grants": "bounded",
                              "summary": f"pattern = circuit on sampled inputs (|overlap| {rep['fidelity']:.12f})"})
    rep["decided_by"] = [check]
    value, b = got.get(metric), base.get(metric)
    return done("true_within_delta",
                f"implements the reference within δ; {metric} = {value} against {b} for the naive mapping "
                f"({'%+.1f%%' % (-100 * (1 - value / b)) if b else 'n/a'})", value=value, baseline=b)


def main_targets(dag: Dag, args) -> int:
    targets, _ = load(dag.root)
    rows = [t for t in targets if (not args.node or t["node"] in args.node) and (not args.target or t["name"] in args.target)]
    if args.json:
        print(json.dumps([describe(dag, t, dag.root) for t in rows], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(f"{t['name']}  {t['node']}  metric {t.get('metric', 'N')}" for t in rows) or "no targets")
    return 0


def main_feedback(dag: Dag, args) -> int:
    try:
        rep = feedback(dag, dag.root, args.target, Path(args.candidate).resolve(), args.metric)
    except (KeyError, ValueError) as e:
        print(str(e).strip("'\""), file=sys.stderr)
        return 2
    text = json.dumps(rep, indent=1, ensure_ascii=False, default=str)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0 if rep["verdict"] == "true_within_delta" else 1
