"""
_icp.py — a δ-complete decision procedure over a box (interval constraint propagation by branch and prune).

The procedure decides φ(x) := g_1(x) ≥ 0 ∧ … ∧ g_k(x) ≥ 0 over a box B in the δ-complete sense of Gao, Kong and
Clarke (the procedure behind dReal):

    unsat    no point of B satisfies φ. Sound: every pruned box is pruned because an interval enclosure of some
             g_i lies strictly below 0, and mpmath's interval arithmetic (mpmath.iv) rounds outward, so the
             enclosure contains every value g_i takes on the box.
    δ-sat    a box no wider than `width` on which every g_i's enclosure reaches ≥ -δ, i.e. the δ-weakening
             g_i ≥ -δ may hold there. Its best sampled point is the witness. A δ-sat answer is not a solution of φ:
             callers confirm a witness with an exact computation before calling anything a counterexample.

Integer variables are split on integers: an integer axis of width 0 is a single value, never bisected further.

The functions g are written once and evaluated on intervals: they take the math namespace `m` (mpmath.iv for
the search, mpmath.mp for confirming a point) and one keyword per variable, and must be straight-line
arithmetic with m.sin, m.cos, m.exp, m.log, m.sqrt, m.pi, + - * / and integer powers (no if/else, min/max or
comparisons on the variables, which intervals cannot answer).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from mpmath import iv, mp, mpf


@dataclass
class Var:
    name: str
    lo: float
    hi: float
    integer: bool = False


@dataclass
class Box:
    lo: list
    hi: list

    def widest(self, vars_: list[Var]) -> tuple[int, float]:
        best, w = -1, -1.0
        for i, v in enumerate(vars_):
            d = float(self.hi[i] - self.lo[i])
            if v.integer and d < 1:
                continue
            if d > w:
                best, w = i, d
        return best, max(w, 0.0)

    def mid(self, vars_: list[Var]) -> dict:
        out = {}
        for i, v in enumerate(vars_):
            m = (self.lo[i] + self.hi[i]) / 2
            out[v.name] = int(m // 1) if v.integer else float(m)
        return out


@dataclass
class Decision:
    answer: str                         # unsat | delta-sat | unknown
    boxes: int = 0                      # boxes examined
    pruned: int = 0
    seconds: float = 0.0
    sat_boxes: list = field(default_factory=list)   # [{lo, hi, witness, lower_bounds}] in the order found
    stopped: str = ""                   # why the search stopped early (budget), if it did


def parse_box(spec: dict) -> list[Var]:
    """{x: [lo, hi]} for a real variable, {n: {integers: [lo, hi]}} for an integer one."""
    out = []
    for name, v in spec.items():
        if isinstance(v, dict) and "integers" in v:
            lo, hi = (int(t) for t in v["integers"])
            out.append(Var(name, lo, hi, True))
        else:
            lo, hi = (float(t) for t in v)
            out.append(Var(name, lo, hi, False))
        if out[-1].lo > out[-1].hi:
            raise ValueError(f"box.{name}: lower end above upper end")
    return out


def _as_list(r) -> list:
    return list(r) if isinstance(r, (list, tuple)) else [r]


def enclose(fn, vars_: list[Var], box: Box) -> list:
    """Interval enclosures of every g_i on the box."""
    point = {v.name: iv.mpf([box.lo[i], box.hi[i]]) for i, v in enumerate(vars_)}
    return [iv.mpf(g) for g in _as_list(fn(iv, **point))]


def evaluate(fn, point: dict, dps: int = 50) -> list[float]:
    """g_i at one point, at `dps` decimal digits (mpmath.mp), as floats."""
    with mp.workdps(dps):
        vals = _as_list(fn(mp, **{k: (int(v) if isinstance(v, int) else mpf(v)) for k, v in point.items()}))
        return [float(mpf(g)) for g in vals]


def decide(fn, vars_: list[Var], delta: float, width: float | None = None, max_boxes: int = 200_000,
           max_sat: int = 1, seconds: float = 120.0) -> Decision:
    """Branch and prune: unsat, or δ-sat boxes (up to max_sat of them), or unknown if a budget ran out."""
    width = delta if width is None else width
    t0 = time.monotonic()
    stack = [Box([v.lo for v in vars_], [v.hi for v in vars_])]
    d = Decision("unsat")
    while stack:
        if d.boxes >= max_boxes or time.monotonic() - t0 > seconds:
            d.answer, d.stopped = "unknown", (f"budget: {d.boxes} boxes" if d.boxes >= max_boxes
                                              else f"budget: {seconds:g} s")
            break
        box = stack.pop()
        d.boxes += 1
        enc = enclose(fn, vars_, box)
        if any(float(e.b) < 0 for e in enc):          # some g_i < 0 on the whole box: no solution here
            d.pruned += 1
            continue
        i, w = box.widest(vars_)
        if i < 0 or w <= width:                        # small enough and every g_i reaches >= 0 >= -delta
            if all(float(e.b) >= -delta for e in enc):
                d.sat_boxes.append(_witness(fn, vars_, box))
                if len(d.sat_boxes) >= max_sat:
                    d.answer = "delta-sat"
                    break
            continue
        lo, hi = list(box.lo), list(box.hi)
        if vars_[i].integer:
            cut = (box.lo[i] + box.hi[i]) // 2
            left_hi, right_lo = cut, cut + 1
        else:
            cut = (box.lo[i] + box.hi[i]) / 2
            left_hi = right_lo = cut
        a = Box(lo, hi[:i] + [left_hi] + hi[i + 1:])
        b = Box(lo[:i] + [right_lo] + lo[i + 1:], hi)
        stack += [b, a]                                # depth first, left half first
    if d.answer == "unsat" and d.sat_boxes:
        d.answer = "delta-sat"                         # the search finished with fewer than max_sat boxes
    d.seconds = round(time.monotonic() - t0, 3)
    return d


def _witness(fn, vars_: list[Var], box: Box) -> dict:
    """The best of the box's midpoint and corners: the point where min_i g_i is largest."""
    cands = [box.mid(vars_)]
    if len(vars_) <= 4:
        for mask in range(2 ** len(vars_)):
            cands.append({v.name: (box.hi[i] if mask >> i & 1 else box.lo[i]) for i, v in enumerate(vars_)})
    best, score = cands[0], float("-inf")
    for c in cands:
        c = {k: (int(val) if vars_[j].integer else float(val)) for j, (k, val) in enumerate(c.items())}
        s = min(evaluate(fn, c, dps=30))
        if s > score:
            best, score = c, s
    return {"lo": [float(x) for x in box.lo], "hi": [float(x) for x in box.hi], "witness": best,
            "margin_estimate": score}


def simplify(point: dict, vars_: list[Var], fails) -> dict:
    """A simpler point that still fails: each coordinate in turn takes the simplest value that keeps `fails(point)`
    true (box ends, 0, then fewer significant digits; for integers the smallest value). Delta debugging over the
    coordinates' digits; the result is a counterexample a person can read."""
    cur = dict(point)
    for v in vars_:
        x = cur[v.name]
        if v.integer:
            cands = [int(v.lo)] + list(range(int(v.lo) + 1, min(int(x), int(v.lo) + 64)))
            lo, hi = int(v.lo), int(x)                 # bisect toward the lower end while it keeps failing
            while lo < hi:
                m = (lo + hi) // 2
                if fails({**cur, v.name: m}):
                    hi = m
                else:
                    lo = m + 1
            cands.append(hi)
        else:
            cands = [v.lo, v.hi] + ([0.0] if v.lo <= 0 <= v.hi else []) + [float(f"{x:.{k}g}") for k in range(1, 16)]
        for c in cands:
            if (v.lo <= c <= v.hi) and c != x and fails({**cur, v.name: c}):
                cur[v.name] = c
                break
    return cur
