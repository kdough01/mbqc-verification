"""
differential/formal_coordinates — the coordinates ConvexPatch uses are an affine image of the honeycomb's true geometry, so convexity means convexity in the plane.

What it checks
    ConvexPatch (formal/MBQCSpec/LatticePatch.lean) asks that every lattice site whose `point` lies in the convex
    hull of the patch's points belongs to the patch, with point p = (3i + s, 3j + s) (`pt`). That is the right
    notion only if these coordinates are an affine image of the sites' positions in the plane (convex hulls are
    preserved by invertible affine maps). This test checks that `pt`, evaluated by Lean, is such an image, and,
    directly, that on random patches the sites inside the convex hull in Lean's coordinates are exactly the sites
    inside the Euclidean convex hull. It does not evaluate ConvexPatch itself, which uses Mathlib's convexHull over
    the reals (not computable); that Mathlib's convexHull is the usual convex hull is trusted.

How it works
    1. Lean evaluates pt p for every site of the window |i|, |j| ≤ radius (the export of
       differential/formal_lattice, checks/differential/_formal_eval.py).
    2. Fits the affine map from Euclidean positions (checks/_shared/graph_states.py) to Lean's pt on three sites,
       checks that it is invertible, and that it maps every site of the window exactly.
    3. For `patches` random sets of 2 to 12 sites, compares the set of window sites inside the convex hull computed
       in Lean's coordinates with the set inside the Euclidean convex hull.

Parameters
    radius    the window (default 4)
    patches   random patches (default 200)
    seed      default 0

Passes when
    The map is affine and invertible on the whole window, and the two hulls contain the same sites for every patch.

Fails when
    Any site or patch differs, or Lean is unavailable (error).

Grants
    tested (faithfulness) for the convexity condition's coordinates.

Example
    - test: differential/formal_coordinates
      params: {radius: 4, patches: 200}
"""

from __future__ import annotations

import random

from checks._framework import Result
from checks._shared.graph_states import convex_hull, euclid, in_hull

from . import _formal_eval as fe

PARAMS = {"radius": {"type": "integer", "minimum": 2, "maximum": 8}, "patches": {"type": "integer", "minimum": 0},
          "seed": {"type": "integer"}}
REQUIRED = []


def solve3(rows, rhs):
    """Solve a 3 × 3 linear system by Cramer's rule."""
    def det(m):
        return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    d = det(rows)
    out = []
    for k in range(3):
        m = [list(r) for r in rows]
        for i in range(3):
            m[i][k] = rhs[i]
        out.append(det(m) / d)
    return out


def run(node, params, ctx):
    radius, n_patches, seed = params.get("radius", 4), params.get("patches", 200), params.get("seed", 0)
    W = fe.window(radius)
    try:
        rows = fe.run(ctx, fe.lattice_body(radius))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    pt = {tuple(map(int, r[1:4])): (int(r[5]), int(r[6])) for r in rows if r[0] == "SITE"}
    if set(pt) != set(W):
        return Result("fail", summary=f"Lean printed pt for {len(pt)} of {len(W)} sites", evidence={})
    base = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
    M = [[euclid(*p)[0], euclid(*p)[1], 1.0] for p in base]
    fx = solve3(M, [pt[p][0] for p in base])
    fy = solve3(M, [pt[p][1] for p in base])
    det = fx[0] * fy[1] - fx[1] * fy[0]
    worst = max(max(abs(fx[0] * x + fx[1] * y + fx[2] - pt[p][0]), abs(fy[0] * x + fy[1] * y + fy[2] - pt[p][1]))
                for p in W for (x, y) in [euclid(*p)])
    r = random.Random(seed)
    inner = [p for p in W if abs(p[0]) <= radius - 2 and abs(p[1]) <= radius - 2]
    bad_patches = []
    for k in range(n_patches):
        P = r.sample(inner, r.randint(2, 12))
        lean_hull = convex_hull([tuple(map(float, pt[p])) for p in P])
        geo_hull = convex_hull([euclid(*p) for p in P])
        a = {q for q in W if in_hull(lean_hull, tuple(map(float, pt[q])))}
        b = {q for q in W if in_hull(geo_hull, euclid(*q))}
        if a != b and len(bad_patches) < 5:
            bad_patches.append({"patch": [list(p) for p in P], "only_lean": [list(q) for q in a - b],
                                "only_euclid": [list(q) for q in b - a]})
    ev = {"radius": radius, "sites": len(W), "map_x": fx, "map_y": fy, "determinant": det, "max_residual": worst,
          "patches": n_patches, "seed": seed, "disagreements": bad_patches}
    if abs(det) < 1e-9 or worst > 1e-6:
        return Result("fail", summary="Lean's pt is not an invertible affine image of the honeycomb's positions",
                      evidence=ev)
    if bad_patches:
        return Result("fail", summary="the convex hulls in Lean's and in Euclidean coordinates contain different "
                                      "sites", evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"Lean's pt is an invertible affine image of the honeycomb's Euclidean positions on all {len(W)} sites of the "
        f"window (determinant {det:.3f}), and on {n_patches} random patches the convex hulls in the two coordinate "
        f"systems contain the same sites"))
