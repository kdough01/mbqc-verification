"""smt/delta_sat: the δ-complete search proves a claim on a box, refutes it only with a confirmed counterexample,
calls near misses true within δ, and says inconclusive when its budget runs out. Proposals may use it."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from checks.smt._icp import decide, evaluate, parse_box, simplify
from checks.smt.delta_sat import run
from dagtool.suites import suite_diff, validate_suite

from test_proposals import NS, TID, repo  # noqa: F401

PRED = "pred/claims.py"
CLAIMS = """
def sin_below_x(m, x):
    return [m.sin(x) - x]

def quadratic_bound(m, n):
    return [n**2 - 10 * n - 5]

def holds_quadratic(n):
    return n * n <= 10 * n + 5

def holds_always(n):
    return True

def touches_one(m, x):
    return [x - 1]

def just_below_one(m, x):
    return [x - 1 - 1e-12]

def plane(m, x, y):
    return [x * y - 1 - x]
"""


def check(tmp_path: Path, params: dict):
    (tmp_path / "pred").mkdir(exist_ok=True)
    (tmp_path / PRED).write_text(CLAIMS, encoding="utf-8")
    node = SimpleNamespace(id="t", code=[PRED])
    return run(node, params, SimpleNamespace(root=tmp_path))


def test_unsat_proves_the_claim_on_the_box(tmp_path):
    r = check(tmp_path, {"negation": f"{PRED}:sin_below_x", "box": {"x": [0.1, 3.0]}})
    assert (r.outcome, r.grants) == ("pass", "bounded")
    assert r.evidence["answer"] == "unsat" and "x in [0.1, 3]" == r.domain


def test_a_confirmed_counterexample_refutes_and_is_simplified(tmp_path):
    r = check(tmp_path, {"negation": f"{PRED}:quadratic_bound", "confirm": f"{PRED}:holds_quadratic",
                         "box": {"n": {"integers": [2, 400]}}})
    assert (r.outcome, r.grants) == ("fail", "refuted")
    assert r.evidence["minimized_counterexample"] == {"n": 11}       # the first n where n^2 > 10n + 5
    assert r.evidence["violation_margin"] > 0


def test_the_claim_itself_decides_whether_a_candidate_counts(tmp_path):
    """A δ-sat witness is only a candidate: when the exact claim says it holds there, nothing is refuted."""
    r = check(tmp_path, {"negation": f"{PRED}:quadratic_bound", "confirm": f"{PRED}:holds_always",
                         "box": {"n": {"integers": [2, 40]}}, "max_candidates": 100})
    assert r.outcome == "pass" and r.grants == "empirical"
    assert "true within" in r.summary


def test_near_misses_are_true_within_delta(tmp_path):
    """x <= 1 on [0, 1]: the negation x - 1 >= 0 holds only at x = 1, with margin 0, which is not above δ."""
    r = check(tmp_path, {"negation": f"{PRED}:touches_one", "box": {"x": [0.0, 1.0]}, "delta": 1e-9})
    assert (r.outcome, r.grants) == ("pass", "empirical")
    assert r.evidence["near_misses"] and all(n["margin"] <= 1e-9 for n in r.evidence["near_misses"])


def test_strictly_inside_is_unsat(tmp_path):
    r = check(tmp_path, {"negation": f"{PRED}:just_below_one", "box": {"x": [0.0, 1.0]}})
    assert (r.outcome, r.grants) == ("pass", "bounded")


def test_running_out_of_budget_is_inconclusive_not_a_pass(tmp_path):
    r = check(tmp_path, {"negation": f"{PRED}:sin_below_x", "box": {"x": [0.1, 3.0]}, "max_boxes": 5})
    assert r.outcome == "skip" and r.grants is None and "inconclusive" in r.summary


def test_a_tangency_is_not_called_a_proof(tmp_path):
    """sin(x) <= x touches at 0: the search keeps finding δ-boxes there and stops at the candidate limit."""
    r = check(tmp_path, {"negation": f"{PRED}:sin_below_x", "box": {"x": [0.0, 3.0]}, "max_candidates": 5})
    assert r.outcome == "skip"


def test_two_variables_and_soundness_of_pruning():
    d = decide(lambda m, x, y: [x * y - 1 - x], parse_box({"x": [0, 1], "y": [0, 1]}), 1e-9)
    assert d.answer == "unsat"
    # every point of a pruned box really violates the negation: spot-check a grid
    assert all(min(evaluate(lambda m, x, y: [x * y - 1 - x], {"x": i / 7, "y": j / 7})) < 0
               for i in range(8) for j in range(8))


def test_simplify_keeps_failing():
    vars_ = parse_box({"x": [0.0, 10.0]})
    small = simplify({"x": 7.123456789}, vars_, lambda p: p["x"] > 5)
    assert small["x"] == 10.0 or small["x"] in (7.0, 7.1)
    assert small["x"] > 5


SMT_CHECKS = """def neg(m, a, b):
    return [a + (b - a) - b - 1]

def claim(a, b):
    return a + (b - a) == b
"""


def smt_suite(**params):
    return {"claim_type": "exact_statement", "checks": [
        {"test": "smt/delta_sat", "name": "box", "rationale": "the identity over a box of reals",
         "params": {"negation": "checks.py:neg", "confirm": "checks.py:claim",
                    "box": {"a": [0, 10], "b": [0, 10]}, **params}}]}


def test_a_proposal_may_use_smt_with_its_own_predicates(repo):  # noqa: F811
    errs, out = validate_suite(repo, TID, NS, smt_suite(delta=1e-9), SMT_CHECKS)
    assert errs == []
    assert out[0]["params"]["negation"] == f"dag/predicates/{TID}.py:neg"
    assert out[0]["params"]["confirm"] == f"dag/predicates/{TID}.py:claim"


@pytest.mark.parametrize("params,needle", [({"delta": 0.5}, "delta must be in"),
                                           ({"max_boxes": 10 ** 9}, "max_boxes"),
                                           ({"negation": "other.py:neg"}, "negation must be checks.py")])
def test_smt_limits_are_enforced(repo, params, needle):  # noqa: F811
    errs, _ = validate_suite(repo, TID, NS, smt_suite(**params), SMT_CHECKS)
    assert any(needle in e for e in errs), errs


def test_suite_diff_reads_delta_and_box():
    a = smt_suite(delta=1e-9)
    assert suite_diff(a, smt_suite(delta=1e-12))["tightened"] == ["box"]
    assert suite_diff(a, smt_suite(delta=1e-6))["loosened"] == ["box"]
    wide = smt_suite(delta=1e-9)
    wide["checks"][0]["params"]["box"] = {"a": [-5, 20], "b": [0, 10]}
    assert suite_diff(a, wide)["tightened"] == ["box"]
    assert suite_diff(wide, a)["loosened"] == ["box"]
