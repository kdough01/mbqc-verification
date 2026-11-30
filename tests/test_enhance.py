"""dagtool enhance-*: a cheaper construction is scored against the theorem's frozen reference circuit. The verifier
checks equivalence and counts resources against the naive Graphix mapping; a proposal cannot pick the reference,
the tolerance or the metric, and a broken construction is reported as such."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from dagtool import enhance as en
from dagtool.model import load_dag

from test_proofs import REPO

T = "trotter2_n2_r3"


@pytest.fixture(scope="module")
def dag():
    return load_dag(REPO)


@pytest.fixture(scope="module")
def ref_qasm(dag):
    return en.describe(dag, en.target(REPO, T), REPO)["reference_qasm"]


def cand(tmp_path: Path, qasm: str, **spec) -> Path:
    d = tmp_path / "c"
    d.mkdir(exist_ok=True)
    (d / "candidate.qasm").write_text(qasm)
    (d / "enhance.json").write_text(json.dumps({"target": T, **spec}))
    return d


def test_targets_name_real_nodes_and_compile(dag):
    targets, toolbox = en.load(REPO)
    assert targets and all(t["node"] in dag.nodes for t in targets)
    assert set(toolbox["compilers"]) <= {"graphix", "graphix_opt"}
    d = en.describe(dag, en.target(REPO, T), REPO)
    assert d["baseline_compiler"] == "graphix" and d["baseline_resources"]["N"] > 0 and d["qubits"] == 2
    with pytest.raises(KeyError):
        en.target(REPO, "nope")


def test_a_cheaper_equivalent_construction_is_true_with_its_reduction(dag, ref_qasm, tmp_path):
    d = cand(tmp_path, ref_qasm, compiler="graphix_opt",
             passes=[{"name": "transpile", "params": {"optimization_level": 3}}, {"name": "optimize_1q"}])
    r = en.feedback(dag, REPO, T, d)
    assert r["verdict"] == "true_within_delta" and r["source"] == "enhancement"
    e = r["enhancement"]
    assert e["equivalence"]["method"] == "unitary" and e["equivalence"]["distance"] <= 1e-9
    assert e["metric"] == "N" and e["value"] < e["baseline"] and r["reduction"]["N"] > 0
    assert r["fidelity"] == pytest.approx(1.0, abs=1e-8)
    assert e["candidate_fingerprint"] and "OPENQASM" in e["final_qasm"]
    same = en.feedback(dag, REPO, T, cand(tmp_path, ref_qasm, compiler="graphix"))
    assert same["reduction"]["N"] == 0                    # the reference, compiled naively, is the baseline
    m = en.feedback(dag, REPO, T, d, metric="E")
    assert m["enhancement"]["metric"] == "E" and m["enhancement"]["value"] == m["resources"]["E"]


def test_a_construction_that_changes_the_operation_is_refuted(dag, ref_qasm, tmp_path):
    bad = ref_qasm.replace("rzz(0.45338694718168215)", "rzz(0.46)", 1)
    assert bad != ref_qasm
    r = en.feedback(dag, REPO, T, cand(tmp_path, bad, compiler="graphix_opt"))
    assert r["verdict"] == "refuted" and "does not implement the reference" in r["reason"]
    assert r["violation_margin"] > 1e-9 and r["decided_by"][0]["grants"] == "refuted"
    wide = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\nh q[0];\n'
    assert en.feedback(dag, REPO, T, cand(tmp_path, wide))["verdict"] == "refuted"


@pytest.mark.parametrize("spec,needle", [
    ({"compiler": "cabaliser"}, "compiler must be one of"),
    ({"passes": [{"name": "my_pass"}]}, "unknown pass"),
    ({"passes": [{"name": "transpile", "params": {"optimization_level": 7}}]}, "must be one of"),
    ({"passes": [{"name": "optimize_1q"}, {"name": "optimize_1q"}]}, "listed twice"),
    ({"delta": 0.5}, "unknown field delta"),
    ({"reference": "x"}, "unknown field reference"),
])
def test_the_toolbox_rules_are_enforced(dag, ref_qasm, tmp_path, spec, needle):
    r = en.feedback(dag, REPO, T, cand(tmp_path, ref_qasm, **spec))
    assert r["verdict"] == "refuted" and needle in r["reason"]


def test_random_states_above_the_unitary_limit(dag, ref_qasm, tmp_path, monkeypatch):
    real = en.load

    def small(root):
        targets, toolbox = real(root)
        return targets, {**toolbox, "limits": {**toolbox["limits"], "max_qubits_unitary": 1}}
    monkeypatch.setattr(en, "load", small)
    r = en.feedback(dag, REPO, T, cand(tmp_path, ref_qasm, compiler="graphix"))
    assert r["verdict"] == "true_within_delta" and "random input states" in r["enhancement"]["equivalence"]["method"]


def test_plugins_run_only_with_an_adapter_and_their_environment(dag, ref_qasm, tmp_path, monkeypatch):
    r = en.feedback(dag, REPO, T, cand(tmp_path, ref_qasm, plugin="t1_fmcc_dac"))
    assert r["verdict"] == "refuted" and "no adapter yet" in r["reason"]
    script = tmp_path / "copy_plugin.py"
    script.write_text("import sys, shutil\nargs = sys.argv\nshutil.copy(args[args.index('--in') + 1], "
                      "args[args.index('--out') + 1])\n")
    real = en.load

    def with_plugin(root):
        targets, toolbox = real(root)
        plugins = {**toolbox["plugins"], "copy": {"thrust": "test", "describe": "copies", "env": "COPY_PY",
                                                    "command": str(script)}}
        return targets, {**toolbox, "plugins": plugins}
    monkeypatch.setattr(en, "load", with_plugin)
    r = en.feedback(dag, REPO, T, cand(tmp_path, ref_qasm, plugin="copy"))
    assert r["verdict"] == "refuted" and "needs COPY_PY" in r["reason"]
    monkeypatch.setenv("COPY_PY", sys.executable)
    r = en.feedback(dag, REPO, T, cand(tmp_path, ref_qasm, plugin="copy", compiler="graphix_opt"))
    assert r["verdict"] == "true_within_delta" and r["enhancement"]["plugin"] == "copy"


def test_cli(ref_qasm, tmp_path):
    d = cand(tmp_path, ref_qasm, compiler="graphix_opt")
    run = lambda *a: subprocess.run([sys.executable, "-m", "dagtool", "--root", str(REPO), *a],  # noqa: E731
                                    capture_output=True, text=True, cwd=REPO)
    p = run("enhance-feedback", "--target", T, "--candidate", str(d))
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["verdict"] == "true_within_delta"
    p = run("enhance-targets", "--json", "--target", T)
    assert json.loads(p.stdout)[0]["target"] == T
    assert run("enhance-feedback", "--target", "nope", "--candidate", str(d)).returncode == 2
