"""
bound/holds — a stated bound holds for what the construction actually achieves, at every point of a finite domain.

What it checks
    That at every point of a finite domain the quantity the construction achieves (computed by a function, e.g. by
    building the pattern and counting its measured ports) is within the stated bound: at most the bound for an upper
    bound, at least it for a lower bound. The verifier forms the comparison itself; the proposal only supplies the
    two functions, so it cannot pass by writing its own test.

How it works
    1. Loads FILE.py:QUANTITY and FILE.py:BOUND (checks/_shared/predicates.py); the file must be listed under the
       node's code:, so a change to it makes the evidence stale.
    2. Enumerates the domain in lexicographic order (ranges are inclusive integers), as finite/exhaustive does.
    3. Compares the two numbers at every point (integers and fractions exactly, floats to 1e-12 relative) and stops
       at the first violation. Records how tight the bound is: the point where quantity / bound is closest to 1.

Parameters
    functions   FILE.py holding both functions (one keyword argument per domain variable, each returns a number)
    quantity    the function computing what the construction achieves
    bound       the function computing the stated bound
    direction   upper (quantity <= bound) or lower (quantity >= bound)
    domain      {VAR: {range: [LOW, HIGH]} | {values: [...]}, ...}
    max_points  the largest domain allowed (default 100,000)

Passes when
    The quantity is within the bound at every point.

Fails when
    It is not at some point (refuted); that point, the quantity and the bound are recorded.

Grants
    bounded: the bound holds on exactly that domain.

Example
    - test: bound/holds
      params:
        functions: dag/predicates/paper.p_abc.theorem_1__resources.py
        quantity: measured_ports
        bound: bound
        direction: upper
        domain: {K: {range: [1, 30]}, w: {range: [1, 8]}, n: {range: [1, 8]}}
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.predicates import load_predicate
from checks.bound._common import describe, number, points, show, within

PARAMS = {
    "functions": {"type": "string"},
    "quantity": {"type": "string"},
    "bound": {"type": "string"},
    "direction": {"enum": ["upper", "lower"]},
    "domain": {"type": "object", "minProperties": 1, "additionalProperties": {"type": "object"}},
    "max_points": {"type": "integer", "minimum": 1},
}
REQUIRED = ["functions", "quantity", "bound", "direction", "domain"]


def run(node, params, ctx):
    direction, domain = params["direction"], params["domain"]
    try:
        q = load_predicate(node, f"{params['functions']}:{params['quantity']}", ctx.root)
        b = load_predicate(node, f"{params['functions']}:{params['bound']}", ctx.root)
        size, pts = points(domain, int(params.get("max_points", 100_000)))
    except (ValueError, AttributeError, OSError) as e:
        return Result("error", summary=f"bound/holds: {e}")
    dom, tightest, gap = describe(domain), None, None
    try:
        for p in pts:
            qv, bv = number(q(**p), "quantity"), number(b(**p), "bound")
            if not within(qv, bv, direction):
                return Result("fail", "refuted", f"counterexample {p}",
                              summary=f"the bound fails at {p}: quantity {show(qv)} vs bound {show(bv)}",
                              evidence={"counterexample": p, "quantity": qv, "bound": bv, "direction": direction,
                                        "domain": dom})
            g = abs(float(bv) - float(qv)) / max(1.0, abs(float(bv)))
            if gap is None or g < gap:
                gap, tightest = g, {"point": p, "quantity": qv, "bound": bv}
    except (ValueError, TypeError, ArithmeticError) as e:
        return Result("error", summary=f"bound/holds: {e}")
    sign = "≤" if direction == "upper" else "≥"
    return Result("pass", "bounded", dom,
                  summary=f"quantity {sign} bound at all {size} points of {dom}; tightest at {tightest['point']}: "
                          f"{show(tightest['quantity'])} vs {show(tightest['bound'])}",
                  evidence={"points": size, "domain": dom, "direction": direction, "tightest": tightest,
                            "relative_gap": gap})
