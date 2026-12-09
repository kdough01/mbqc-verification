"""
differential/formal_grid — Lean's grid a b is the a × b square lattice.

What it checks
    That GraphState.grid (formal/MBQCSpec/GraphState.lean), evaluated by Lean, has exactly the edges of the a × b
    square lattice with vertex (r, c) numbered r·b + c: horizontal and vertical nearest neighbours, nothing else.
    A pass says the target graph of the theorem is the square-lattice cluster state's graph on every size tried.

How it works
    1. Lean evaluates grid a b i j for every i < j < a·b and prints the pairs where it is true
       (checks/differential/_formal_eval.py).
    2. An independent construction of the square lattice (checks/_shared/graph_states.py, square_grid) gives the
       expected edges; the two edge sets are compared exactly.

Parameters
    max_side    every a, b from 1 to max_side (default 7)

Passes when
    The edge sets are equal for every size.

Fails when
    Any size differs (the first ones are recorded), or Lean is unavailable (error).

Grants
    tested (faithfulness) for the grid.

Example
    - test: differential/formal_grid
      params: {max_side: 7}
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.graph_states import square_grid

from . import _formal_eval as fe

PARAMS = {"max_side": {"type": "integer", "minimum": 1, "maximum": 12}}
REQUIRED = []


def lean_body(sizes: list[tuple[int, int]]) -> str:
    return f"""
#eval show IO Unit from do
  for (a, b) in ({fe.lean_list(sizes, lambda s: f"({s[0]}, {s[1]})")} : List (ℕ × ℕ)) do
    let es := (List.range (a * b)).flatMap fun i => (List.range (a * b)).filterMap fun j =>
      if decide (i < j) && grid a b i j then some s!"{{i}}-{{j}}" else none
    say ["GRID", toString a, toString b, ";".intercalate es]
"""


def run(node, params, ctx):
    side = params.get("max_side", 7)
    sizes = [(a, b) for a in range(1, side + 1) for b in range(1, side + 1)]
    try:
        rows = fe.run(ctx, lean_body(sizes))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    got = {(int(r[1]), int(r[2])): {frozenset(int(x) for x in e.split("-")) for e in r[3].split(";") if e}
           for r in rows if r[0] == "GRID"}
    bad = []
    for a, b in sizes:
        want = square_grid(a, b).edges()
        if got.get((a, b)) != want:
            have = got.get((a, b))
            bad.append({"a": a, "b": b, "missing_in_lean": sorted(map(sorted, want - (have or set())))[:6],
                        "extra_in_lean": sorted(map(sorted, (have or set()) - want))[:6], "printed": have is not None})
    ev = {"sizes": len(sizes), "max_side": side, "disagreements": bad[:10]}
    if bad:
        return Result("fail", summary=f"grid differs from the square lattice for {len(bad)} size(s) "
                                      f"(first: {bad[0]['a']} × {bad[0]['b']})", evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"Lean's grid a b has exactly the edges of the a × b square lattice for all {len(sizes)} sizes with "
        f"a, b ≤ {side}"))
