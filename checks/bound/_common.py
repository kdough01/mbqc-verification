"""Shared by bound/holds and bound/improves: the domain, the numbers, the comparison."""
from __future__ import annotations

import itertools
import math
from fractions import Fraction

from checks.finite.exhaustive import axis, describe  # noqa: F401  (same domain form as finite/exhaustive)

REL_TOL = 1e-12          # floats only; integers and fractions compare exactly


def points(domain: dict, cap: int):
    axes = {k: axis(k, v) for k, v in domain.items()}
    size = 1
    for v in axes.values():
        size *= len(v)
    if size > cap:
        raise ValueError(f"the domain has {size} points, more than max_points = {cap}")
    names = list(axes)
    return size, (dict(zip(names, vals)) for vals in itertools.product(*axes.values()))


def number(v, what: str):
    """A real number from a quantity or bound function (bool, None, NaN and complex are refused)."""
    if isinstance(v, tuple):
        v = v[0]
    if isinstance(v, bool) or not isinstance(v, (int, float, Fraction)):
        raise ValueError(f"{what} returned {v!r}, not a number")
    if isinstance(v, float) and not math.isfinite(v):
        raise ValueError(f"{what} returned {v!r}")
    return v


def within(a, b, direction: str) -> bool:
    """a <= b (upper) or a >= b (lower), with a relative tolerance for floats only."""
    if isinstance(a, float) or isinstance(b, float):
        slack = REL_TOL * max(1.0, abs(float(a)), abs(float(b)))
        return float(a) <= float(b) + slack if direction == "upper" else float(a) >= float(b) - slack
    return a <= b if direction == "upper" else a >= b


def show(v) -> str:
    return str(v) if not isinstance(v, float) else f"{v:.6g}"
