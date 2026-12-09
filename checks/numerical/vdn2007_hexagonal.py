"""
numerical/vdn2007_hexagonal — the published hexagonal-to-cluster construction, rebuilt from the paper, gives the a × b cluster state and costs 16 honeycomb sites per qubit in the bulk under the convex-patch count.

What it checks
    That the construction of Van den Nest et al. (NJP 9, 204 (2007), Thm 11 and Fig. 2), rebuilt here from the
    paper alone (checks/_shared/vdn2007.py: sigma_y on one honeycomb sublattice, sigma_z on a quarter of the
    triangular lattice, then the figure's three classes of kagome vertices), turns the honeycomb graph state on a
    convex patch into exactly the a × b cluster state, and how many honeycomb sites it uses when every site in the
    patch's convex hull is counted (the count of ConvexPatch, the OP1 theorem's cost). The bulk density is computed
    exactly from the construction's period. A pass says the OP1 theorem's count, applied to the published
    construction, gives the published 16 sites per qubit, so OP1's 4 is measured on the same scale.

How it works
    1. For each size, takes the honeycomb sites in the parallelogram of the outputs' a × b cells and the
       published operations, in order (checks/_shared/vdn2007.py).
    2. Runs them with the graph rules (checks/_shared/graph_states.py), also with the measurements of each step in
       `orders` random orders, and checks that exactly the a × b grid is left on the outputs.
    3. For sizes up to stim_max_side, runs them in a Stim simulation three times (outcomes all 0, all 1, random)
       and checks the state is the grid's graph state up to Pauli corrections.
    4. Counts the honeycomb sites in the patch's Euclidean convex hull; per qubit, the count over a·b.
    5. Bulk density: honeycomb sites per output in one period of the construction, 2 × det(U1, U2) / 2.

Parameters
    max_side        squares a = b from 1 to max_side, plus a few rectangles (default 10)
    stim_max_side   simulate in Stim up to this side (default 4)
    orders          random orders per size (default 3)
    seed            default 0

Passes when
    Every size gives exactly the grid (and the right state, where simulated), the bulk density is 16, and the count
    per qubit falls with the size towards it (always above 16, and within 1.5 of 16 at the largest size).

Fails when
    Any size gives another graph or state, the density is not 16, or the counts do not approach 16.

Grants
    empirical, on the sizes run.

Cost
    About a minute at the default sizes (the largest patch has about 1,600 sites).

Example
    - test: numerical/vdn2007_hexagonal
      params: {max_side: 10, stim_max_side: 4}
"""

from __future__ import annotations

import random

from checks._framework import Result
from checks._shared import vdn2007 as vdn
from checks._shared.graph_states import Physical, sites_in_hull

PARAMS = {"max_side": {"type": "integer", "minimum": 2, "maximum": 16},
          "stim_max_side": {"type": "integer", "minimum": 0, "maximum": 6},
          "orders": {"type": "integer", "minimum": 0, "maximum": 20}, "seed": {"type": "integer"}}
REQUIRED = []


def run_graph(sites, ops):
    g = vdn.source_graph(sites)
    for kind, p in ops:
        if p not in g.adj:
            return None
        if kind == "lc":
            g.local_complement(p)
        else:
            g.delete(p)
    return g


def run(node, params, ctx):
    side, stim_side = params.get("max_side", 10), params.get("stim_max_side", 4)
    n_orders, seed = params.get("orders", 3), params.get("seed", 0)
    sizes = [(n, n) for n in range(1, side + 1)] + [(2, 5), (3, 7), (5, 2)]
    rng = random.Random(seed)
    rows, problems = [], []
    for a, b in sizes:
        sites, outs = vdn.patch(a, b)
        want = vdn.target(outs)
        row = {"a": a, "b": b, "sites": len(sites)}
        if not set(outs.values()) <= set(sites):
            problems.append(f"{a}×{b}: an output lies outside the patch")
            continue
        results = [run_graph(sites, vdn.operations(sites, outs))]
        results += [run_graph(sites, vdn.operations(sites, outs, random.Random(rng.randrange(2 ** 31))))
                    for _ in range(n_orders)]
        row["grid"] = all(g is not None and g.same_as(want) for g in results)
        if not row["grid"]:
            problems.append(f"{a}×{b}: the operations do not leave the grid")
        if max(a, b) <= stim_side:
            ok = []
            for oc in (False, True, None):
                phys = Physical(vdn.source_graph(sites), seed=rng.randrange(2 ** 31))
                for kind, p in vdn.operations(sites, outs):
                    phys.lc(p) if kind == "lc" else phys.measure_z(p, outcome=oc)
                ok.append(phys.graph.same_as(want) and phys.matches(want))
            row["stim"] = all(ok)
            if not all(ok):
                problems.append(f"{a}×{b}: the simulated state is not the grid's graph state")
        hull = len(sites_in_hull(sites))
        row |= {"hull_sites": hull, "per_qubit": round(hull / (a * b), 4)}
        rows.append(row)
    det = abs(vdn.U1[0] * vdn.U2[1] - vdn.U1[1] * vdn.U2[0])          # half-units of (k, r) per output
    bulk = 2 * (det // 2)                                            # 2 honeycomb sites per triangular vertex
    squares = [r["per_qubit"] for r in rows if r["a"] == r["b"]]
    if bulk != 16:
        problems.append(f"bulk density {bulk}, not 16")
    if squares and (any(x <= 16 for x in squares) or any(y > x for x, y in zip(squares, squares[1:]))
                    or squares[-1] - 16 > 1.5):
        problems.append("the counts per qubit do not fall towards 16")
    ev = {"sizes": rows, "bulk_sites_per_qubit": bulk, "output_lattice": [list(vdn.U1), list(vdn.U2)],
          "random_orders": n_orders, "stim_max_side": stim_side, "problems": problems,
          "source": "NJP 9, 204 (2007), Fig. 2 (arXiv:quant-ph/0702116v2, p. 32)"}
    domain = f"a = b ≤ {side} and 2×5, 3×7, 5×2"
    if problems:
        return Result("fail", summary=problems[0], domain=domain, evidence=ev)
    last = rows[side - 1]
    return Result("pass", "empirical", domain, evidence=ev, summary=(
        f"Rebuilt from the paper, the construction gives exactly the a × b cluster state for all {len(rows)} sizes "
        f"(Stim up to {stim_side} × {stim_side}); its convex-patch count per qubit falls from "
        f"{rows[0]['per_qubit']:g} (1 × 1) to {last['per_qubit']:g} ({side} × {side}) towards the bulk value "
        f"{bulk}, the paper's eight hexagons per unit square"))
