"""
differential/formal_lattice — Lean's hexagonal lattice is the honeycomb: its edges are the bonds of a regular honeycomb in the plane.

What it checks
    That GraphState.hexagonal (formal/MBQCSpec/LatticePatch.lean), evaluated by Lean, joins two sites exactly when
    they are nearest neighbours of a regular honeycomb, with site (i, j, s) placed at i·A1 + j·A2 + s·(A1 + A2)/3
    for unit lattice vectors A1, A2 at 60 degrees (so every bond has length 1/√3 and every interior site has three);
    and that `name`, which turns a site into a qubit label, gives distinct labels. A pass says the lattice in the
    theorem is the 2D degree-3 honeycomb of Van den Nest et al.

How it works
    1. Lean evaluates hexagonal.adj p q for every pair of sites in the window |i|, |j| ≤ radius, and name p for
       each site (checks/differential/_formal_eval.py).
    2. Independently, the Euclidean positions above give the expected adjacency (distance equal to the bond length,
       checks/_shared/graph_states.py); the two adjacency sets are compared exactly.
    3. Checks that adjacency is symmetric and irreflexive, that interior sites have degree 3, and that name is
       injective on the window.

Parameters
    radius    the window (default 4: 162 sites, 26,244 pairs)

Passes when
    Lean's adjacency equals the honeycomb's on the window, and the other three properties hold.

Fails when
    Any pair differs, a property fails, or Lean is unavailable (error).

Grants
    tested (faithfulness) for the hexagonal lattice.

Example
    - test: differential/formal_lattice
      params: {radius: 4}
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.graph_states import honeycomb_adjacent

from . import _formal_eval as fe

PARAMS = {"radius": {"type": "integer", "minimum": 1, "maximum": 8}}
REQUIRED = []


def run(node, params, ctx):
    radius = params.get("radius", 4)
    W = fe.window(radius)
    try:
        rows = fe.run(ctx, fe.lattice_body(radius))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    names = {tuple(map(int, r[1:4])): int(r[4]) for r in rows if r[0] == "SITE"}
    lean_adj = {(tuple(map(int, r[1:4])), tuple(map(int, r[4:7]))) for r in rows if r[0] == "ADJ"}
    geo_adj = {(p, q) for p in W for q in W if honeycomb_adjacent(p, q)}
    problems = []
    if set(names) != set(W):
        problems.append(f"Lean printed {len(names)} of {len(W)} sites")
    if len(set(names.values())) != len(names):
        problems.append("name gives two sites the same label")
    only_lean, only_geo = sorted(lean_adj - geo_adj), sorted(geo_adj - lean_adj)
    if only_lean or only_geo:
        problems.append(f"{len(only_lean)} pair(s) adjacent only in Lean, {len(only_geo)} only in the honeycomb")
    if any((q, p) not in lean_adj for p, q in lean_adj) or any(p == q for p, q in lean_adj):
        problems.append("Lean's adjacency is not symmetric and irreflexive")
    interior = [p for p in W if abs(p[0]) < radius and abs(p[1]) < radius]
    degrees = {p: sum(1 for q in W if (p, q) in lean_adj) for p in interior}
    if any(d != 3 for d in degrees.values()):
        problems.append("an interior site does not have degree 3")
    ev = {"radius": radius, "sites": len(W), "pairs": len(W) ** 2, "edges": len(lean_adj) // 2,
          "interior_sites": len(interior), "only_in_lean": [list(map(list, e)) for e in only_lean[:6]],
          "only_in_honeycomb": [list(map(list, e)) for e in only_geo[:6]], "problems": problems}
    if problems:
        return Result("fail", summary="; ".join(problems), evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"Lean's hexagonal adjacency equals the regular honeycomb's bonds on all {len(W) ** 2:,} pairs of a "
        f"{len(W)}-site window; every interior site has degree 3 and name is injective"))
