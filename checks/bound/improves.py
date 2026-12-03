"""
bound/improves — a new bound is at least as good as the bound it improves at every point, and better somewhere.

What it checks
    That a proposed bound improves on an existing one over the existing bound's whole domain: never worse (not
    larger for an upper bound, not smaller for a lower bound) at any point and strictly better at one at least. It
    says nothing about whether the new bound holds: bound/holds checks that on the same node.

How it works
    1. Loads the new bound FILE.py:FUNCTION and the old one OLD.py:FUNCTION (both listed under the node's code:).
    2. Enumerates the domain and compares the two at every point (exactly for integers and fractions).
    3. Records the gain: 1 - (sum of new) / (sum of old) for an upper bound, (sum of new) / (sum of old) - 1 for a
       lower bound, and the points where the new bound is strictly better.

Parameters
    functions   FILE.py holding the new bound
    bound       its function
    original    OLD.py:FUNCTION, the bound being improved
    direction   upper or lower (the same as the original's)
    domain      the original bound's domain: {VAR: {range: [LOW, HIGH]} | {values: [...]}, ...}
    max_points  the largest domain allowed (default 100,000)

Passes when
    The new bound is never worse and strictly better at one point at least.

Fails when
    It is worse at some point, or equal everywhere (no improvement).

Grants
    bounded: the comparison holds on exactly that domain.

Example
    - test: bound/improves
      params:
        functions: dag/predicates/paper.p_abc.theorem_1__resources_better1.py
        bound: bound
        original: dag/predicates/paper.p_abc.theorem_1__resources.py:bound
        direction: upper
        domain: {K: {range: [1, 30]}, w: {range: [1, 8]}, n: {range: [1, 8]}}
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.predicates import load_predicate
from checks.bound._common import describe, number, points, show, within

PARAMS = {
    "functions": {"type": "string"},
    "bound": {"type": "string"},
    "original": {"type": "string"},
    "direction": {"enum": ["upper", "lower"]},
    "domain": {"type": "object", "minProperties": 1, "additionalProperties": {"type": "object"}},
    "max_points": {"type": "integer", "minimum": 1},
}
REQUIRED = ["functions", "bound", "original", "direction", "domain"]


def run(node, params, ctx):
    direction, domain = params["direction"], params["domain"]
    try:
        new = load_predicate(node, f"{params['functions']}:{params['bound']}", ctx.root)
        old = load_predicate(node, params["original"], ctx.root)
        size, pts = points(domain, int(params.get("max_points", 100_000)))
    except (ValueError, AttributeError, OSError) as e:
        return Result("error", summary=f"bound/improves: {e}")
    dom, better, s_new, s_old, best = describe(domain), 0, 0.0, 0.0, None
    try:
        for p in pts:
            nv, ov = number(new(**p), "new bound"), number(old(**p), "original bound")
            if not within(nv, ov, direction):
                return Result("fail", "refuted", f"worse at {p}",
                              summary=f"the new bound is worse at {p}: {show(nv)} vs {show(ov)}",
                              evidence={"worse_at": p, "new": nv, "original": ov, "domain": dom})
            if not within(ov, nv, direction):           # strictly better here
                better += 1
                rel = abs(float(ov) - float(nv)) / max(1e-300, abs(float(ov)))
                if best is None or rel > best["relative"]:
                    best = {"point": p, "new": nv, "original": ov, "relative": rel}
            s_new += float(nv)
            s_old += float(ov)
    except (ValueError, TypeError, ArithmeticError) as e:
        return Result("error", summary=f"bound/improves: {e}")
    if not better:
        return Result("fail", "refuted", dom, summary=f"no improvement: equal to the original at all {size} points",
                      evidence={"points": size, "better_points": 0, "gain": 0.0, "domain": dom})
    gain = (1 - s_new / s_old if direction == "upper" else s_new / s_old - 1) if s_old else 0.0
    return Result("pass", "bounded", dom,
                  summary=f"better at {better} of {size} points, never worse; overall gain {gain:.1%}; largest at "
                          f"{best['point']}: {show(best['new'])} vs {show(best['original'])}",
                  evidence={"points": size, "better_points": better, "gain": round(gain, 6), "best": best,
                            "domain": dom})
