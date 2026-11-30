"""
smt/delta_sat — a δ-complete search for a counterexample over a box: none (proved on the box), or a confirmed one.

What it checks
    A claim of the form "for every x in the box, the claim holds", given as its negation: the conditions
    g_1(x) ≥ 0, …, g_k(x) ≥ 0 that a counterexample would satisfy. The test decides the negation over the box
    in the δ-complete sense of dReal (Gao, Kong and Clarke): either no point of the box satisfies it, or a small
    box satisfies its δ-weakening (every g_i ≥ -δ), whose best point is a candidate counterexample. A candidate
    only refutes the claim after an exact computation confirms it.

How it works
    1. Loads the negation FILE.py:FUNCTION (checks/_shared/predicates.py). It takes the math namespace `m` and
       one keyword per variable and returns the list [g_1, …, g_k]; it is straight-line arithmetic with m.sin,
       m.cos, m.exp, m.log, m.sqrt and m.pi, so the same code runs on intervals and on exact points.
    2. Branch and prune over the box (checks/smt/_icp.py): a box is discarded when the interval enclosure of
       some g_i lies below 0 (mpmath.iv rounds outward, so this is sound), otherwise it is bisected on its
       widest axis (integer axes on integers) until it is no wider than `width`. Searches depth first.
    3. unsat: no candidate anywhere in the box, so the claim holds on the box.
    4. δ-sat: each candidate is confirmed at its witness point by `confirm` (FILE.py:FUNCTION, the claim itself,
       for example an exact simulation, returning a bool or (bool, detail)) or, without it, by evaluating the
       g_i at 50 digits. The violation margin is min_i g_i at the witness; the candidate is a counterexample when
       the confirmation says the claim fails and the margin is above `refute_margin` (default δ). Confirmed
       counterexamples are simplified (box ends, 0, fewer digits, smallest integers) while they keep failing.
       Unconfirmed candidates are near misses: the claim holds there within δ. The search continues past near
       misses, up to `max_candidates`.

Parameters
    negation        FILE.py:FUNCTION returning [g_1, …, g_k]: a counterexample is a point where every g_i ≥ 0
    box             {VAR: [LOW, HIGH]} for a real variable, {VAR: {integers: [LOW, HIGH]}} for an integer one
    delta           the δ of δ-satisfiability (default 1e-9)
    width           a candidate box is at most this wide on every real axis (default δ)
    confirm         optional FILE.py:FUNCTION, the claim as a predicate on one point (True when it holds)
    refute_margin   how far the margin must exceed 0 to count as a counterexample (default δ)
    max_boxes       search budget in boxes (default 200000)
    max_candidates  how many δ-sat candidates to examine before stopping (default 20)
    seconds         search budget in seconds (default 120)

Passes when
    The negation is unsat over the box (grants bounded on the box), or every candidate the search finds is a
    near miss and the search finished (grants empirical on the box: true within δ).

Fails when
    A candidate is confirmed: the claim is refuted at the recorded witness, with its violation margin and the
    simplified counterexample. A search that runs out of budget is a skip (inconclusive), not a pass.

Grants
    bounded on the box when unsat; empirical (true within δ) when only near misses were found; refuted on a
    confirmed counterexample.

Limits
    The δ-complete answer is about the box only, and about the formula as written: whether the formula says what
    the paper says is the faithfulness checks' question. Branch and prune is exponential in the number of
    variables; keep boxes to a few variables. dReal itself is not pinned here (its last release has no wheel for
    the verifier's Python); this is the same decision procedure written on mpmath.

Example
    - test: smt/delta_sat
      name: smt-small-n
      params:
        negation: dag/predicates/paper.p_abc.theorem_1.py:negation
        box: {n: {integers: [2, 64]}, t: [0.0, 1.0]}
        delta: 1.0e-9
        confirm: dag/predicates/paper.p_abc.theorem_1.py:holds
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.predicates import call, load_predicate
from checks.smt._icp import decide, evaluate, parse_box, simplify

PARAMS = {
    "negation": {"type": "string"},
    "box": {"type": "object", "minProperties": 1, "maxProperties": 6,
            "additionalProperties": {"oneOf": [
                {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                {"type": "object", "required": ["integers"], "additionalProperties": False,
                 "properties": {"integers": {"type": "array", "items": {"type": "integer"}, "minItems": 2,
                                             "maxItems": 2}}}]}},
    "delta": {"type": "number", "exclusiveMinimum": 0},
    "width": {"type": "number", "exclusiveMinimum": 0},
    "confirm": {"type": "string"},
    "refute_margin": {"type": "number", "minimum": 0},
    "max_boxes": {"type": "integer", "minimum": 1},
    "max_candidates": {"type": "integer", "minimum": 1},
    "seconds": {"type": "number", "exclusiveMinimum": 0},
}
REQUIRED = ["negation", "box"]


def describe_box(spec: dict) -> str:
    parts = []
    for k, v in spec.items():
        if isinstance(v, dict):
            parts.append(f"{k} in {{{v['integers'][0]}..{v['integers'][1]}}}")
        else:
            parts.append(f"{k} in [{v[0]:g}, {v[1]:g}]")
    return ", ".join(parts)


def run(node, params, ctx) -> Result:
    root = ctx.root
    neg = load_predicate(node, params["negation"], root)
    holds = load_predicate(node, params["confirm"], root) if params.get("confirm") else None
    vars_ = parse_box(params["box"])
    delta = float(params.get("delta", 1e-9))
    threshold = float(params.get("refute_margin", delta))
    domain = describe_box(params["box"])
    d = decide(neg, vars_, delta, width=params.get("width"), max_boxes=int(params.get("max_boxes", 200_000)),
               max_sat=int(params.get("max_candidates", 20)), seconds=float(params.get("seconds", 120)))
    base = {"solver": "branch-and-prune on mpmath.iv (checks/smt/_icp.py)", "delta": delta, "box": params["box"],
            "boxes": d.boxes, "pruned": d.pruned, "search_seconds": d.seconds}

    def confirmed(point: dict) -> tuple[bool, float, object]:
        margin = min(evaluate(neg, point))
        if holds is not None:
            ok, detail = call(holds, point)
            return (not ok) and margin > threshold, margin, detail
        return margin > threshold, margin, None

    near = []
    for cand in d.sat_boxes:
        w = cand["witness"]
        bad, margin, detail = confirmed(w)
        if bad:
            small = simplify(w, vars_, lambda p: confirmed(p)[0])
            s_bad, s_margin, s_detail = confirmed(small)
            return Result("fail", "refuted", domain, summary=(
                f"counterexample at {small} (violation margin {s_margin:.3g} > {threshold:g}); "
                f"found as a δ-sat box after {d.boxes} boxes"),
                evidence=base | {"answer": "delta-sat", "witness": w, "violation_margin": margin,
                                 "minimized_counterexample": small, "minimized_margin": s_margin,
                                 "detail": detail if detail is None else str(detail)[:500],
                                 "near_misses": near})
        near.append({"witness": w, "margin": margin})
    if d.answer == "unknown":
        return Result("skip", None, domain, summary=f"inconclusive: {d.stopped} without a decision "
                                                    f"({len(near)} near miss(es) so far)",
                      evidence=base | {"answer": "unknown", "near_misses": near[:20]})
    if d.answer == "unsat":
        return Result("pass", "bounded", domain, summary=f"no counterexample on {domain}: the negation is unsat "
                                                         f"({d.boxes} boxes, all pruned)",
                      evidence=base | {"answer": "unsat"})
    if len(d.sat_boxes) >= int(params.get("max_candidates", 20)):
        return Result("skip", None, domain, summary=f"inconclusive: {len(near)} near misses, the candidate limit, "
                                                    f"without a counterexample or a finished search",
                      evidence=base | {"answer": "delta-sat", "near_misses": near[:20]})
    return Result("pass", "empirical", domain, summary=(
        f"true within δ={delta:g} on {domain}: {len(near)} δ-sat near miss(es), none confirmed "
        f"(largest margin {max(n['margin'] for n in near):.3g})"),
        evidence=base | {"answer": "delta-sat", "near_misses": near[:20]})
