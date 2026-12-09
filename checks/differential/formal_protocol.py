"""
differential/formal_protocol — the OP1 protocol, run as real operations in a stabilizer simulation, leaves the a × b cluster state, and its patch has exactly 4ab sites and no holes.

What it checks
    That the solution's protocol (formal/MBQCDiscoveries/Universality/ClusterFromHexagonal), as Lean evaluates it,
    does what the theorem says when its operations are carried out as physics: starting from the graph state of
    the patch (the honeycomb's bonds between its sites), every local complementation applied as its local Clifford
    and every Z measurement as a measurement, the qubits left are exactly the outputs, in the a × b square-lattice
    cluster state up to Pauli corrections, whatever the measurement outcomes. It also checks the patch in the plane:
    it contains every honeycomb site inside its Euclidean convex hull, and it has exactly 4ab sites (the Lean
    theorem only says at most 4ab). And it compares Lean's own run of the protocol with the simulation.

How it works
    1. Lean prints, for each size, the patch's sites and their qubit names, the operations in order and the output
       site of each grid vertex; for small sizes it also runs the protocol itself and decides Realizes on the result
       (checks/differential/_formal_eval.py).
    2. Independently (checks/_shared/graph_states.py): builds the patch's graph state from the Euclidean bonds,
       applies the operations in a Stim simulation three times (every outcome 0, every outcome 1, random outcomes),
       and checks the final state against the a × b grid's graph state on the outputs.
    3. Counts the honeycomb sites in the patch's Euclidean convex hull and compares with the patch.
    4. Where Lean ran the protocol: Lean's final graph equals the simulation's, Realizes is true, and for the
       smallest sizes Lean's unmodified PatchProtocol.run gives the same graph as the export's step-by-step run.

Parameters
    max_side      every a, b from 1 to max_side are simulated (default 5)
    lean_run_max  Lean also runs the protocol when a·b is at most this (default 9)
    seed          for the random-outcome branch (default 0)

Passes when
    Every size gives the cluster state in all three branches, exactly 4ab hole-free sites, and agreement with Lean's
    runs.

Fails when
    Any size or branch differs (the first ones are recorded), or Lean is unavailable (error).

Grants
    tested (faithfulness) for the theorem.

Example
    - test: differential/formal_protocol
      params: {max_side: 5, lean_run_max: 9}
"""

from __future__ import annotations

import random

from checks._framework import Result
from checks._shared.graph_states import Graph, Physical, honeycomb_adjacent, parse_dump, sites_in_hull, square_grid

from . import _formal_eval as fe

PARAMS = {"max_side": {"type": "integer", "minimum": 1, "maximum": 8},
          "lean_run_max": {"type": "integer", "minimum": 0, "maximum": 25}, "seed": {"type": "integer"}}
REQUIRED = []
DIRECT_MAX = 2          # PatchProtocol.run without freezing nests closures; only tiny sizes are feasible


def lean_body(sizes, run_sizes, direct_sizes) -> str:
    def pairs(xs):
        return "(" + fe.lean_list(xs, lambda s: f"({s[0]}, {s[1]})") + " : List (ℕ × ℕ))"
    return f"""
def cands (a b : ℕ) : List Site :=
  ((List.range (2 * a + 3)).map fun k => (k : ℤ) - 2).flatMap fun i =>
    ((List.range (a + b + 3)).map fun k => (k : ℤ) - (a : ℤ) - 1).flatMap fun j => [site i j 0, site i j 1]

def patchSites (a b : ℕ) : List Site :=
  (cands a b).filter fun p => decide (p ∈ (ClusterFromHexagonal.protocol a b).patch)

#eval show IO Unit from do
  for (a, b) in {pairs(sizes)} do
    let P := ClusterFromHexagonal.protocol a b
    let ps := patchSites a b
    say ["PCARD", toString a, toString b, toString P.patch.card, toString ps.length]
    for p in ps do
      say (["PSITE", toString a, toString b] ++ siteStr p ++ [toString (name p)])
    let mut k := 0
    for op in P.ops do
      say (["POP", toString a, toString b, toString k] ++ opStr op)
      k := k + 1
    for i in List.range (a * b) do
      let p := ClusterFromHexagonal.out a b i
      say (["POUT", toString a, toString b, toString i] ++ siteStr p ++ [toString (name p)])
  for (a, b) in {pairs(run_sizes)} do
    let P := ClusterFromHexagonal.protocol a b
    let vs := (patchSites a b).map name
    match runFrozen vs (freeze (source hexagonal P.patch) vs) P.ops with
    | none => say ["PRUN", toString a, toString b, "none", "false"]
    | some G => say ["PRUN", toString a, toString b, dump G vs,
        toString (decide (Realizes G (a * b) (grid a b) (name ∘ ClusterFromHexagonal.out a b)))]
  for (a, b) in {pairs(direct_sizes)} do
    let P := ClusterFromHexagonal.protocol a b
    let vs := (patchSites a b).map name
    match P.run hexagonal with
    | none => say ["PDIRECT", toString a, toString b, "none"]
    | some G => say ["PDIRECT", toString a, toString b, dump G vs]
"""


def check_size(a, b, data, seed) -> tuple[list[str], dict]:
    """Problems with one size (empty: it passes), and what was measured."""
    problems = []
    sites = data["sites"]
    names = {p: n for p, n in sites}
    S = [p for p, _ in sites]
    info = {"a": a, "b": b, "sites": len(S), "operations": len(data["ops"])}
    if data.get("card") != (len(S), len(S)):
        problems.append(f"Lean's patch has {data.get('card')} sites by card and by enumeration")
    if len(S) != 4 * a * b:
        problems.append(f"the patch has {len(S)} sites, not 4ab = {4 * a * b}")
    if len(set(names.values())) != len(names):
        problems.append("two sites got the same name")
    if S:
        holes = sites_in_hull(S) - set(S)
        info["sites_in_hull"] = len(S) + len(holes)
        if holes:
            problems.append(f"{len(holes)} honeycomb site(s) inside the convex hull are missing from the patch")
    outs = [data["outs"].get(i) for i in range(a * b)]
    if None in outs or len(set(outs)) != a * b or any(o not in names for o in outs):
        problems.append("the outputs are not a·b distinct sites of the patch")
        return problems, info
    out_names = [names[o] for o in outs]
    source = Graph([names[p] for p in S],
                   [(names[p], names[q]) for p in S for q in S if p < q and honeycomb_adjacent(p, q)])
    grid = square_grid(a, b)
    want = Graph(out_names, [(out_names[i], out_names[j]) for i, j in map(tuple, grid.edges())])
    finals = []
    r = random.Random(seed * 1009 + a * 31 + b)
    for branch in ("all 0", "all 1", "random"):
        phys = Physical(source, seed=r.randrange(2 ** 31))
        for kind, site in data["ops"]:
            v = names.get(site)
            if v is None or v not in phys.graph.adj:
                problems.append(f"operation on {site}, which is not present ({branch})")
                break
            if kind == "lc":
                phys.lc(v)
            else:
                phys.measure_z(v, outcome={"all 0": False, "all 1": True}.get(branch))
        else:
            finals.append(phys.graph)
            if not phys.graph.same_as(want):
                problems.append(f"the qubits left are not the a × b grid on the outputs ({branch})")
            elif not phys.matches(want):
                problems.append(f"the simulated state is not the grid's graph state ({branch})")
    if "run" in data:
        lean_graph, realizes = data["run"]
        if lean_graph == "none":
            problems.append("Lean's run of the protocol failed")
        else:
            if finals and not parse_dump(lean_graph).same_as(finals[0]):
                problems.append("Lean's final graph differs from the simulation's")
            if realizes != "true":
                problems.append("Lean's Realizes is false on its own final graph")
        info["lean_run"] = True
    if "direct" in data:
        info["lean_direct_run"] = True
        if data["direct"] != data.get("run", (None,))[0]:
            problems.append("PatchProtocol.run and the export's step-by-step run differ")
    return problems, info


def run(node, params, ctx):
    side, run_max, seed = params.get("max_side", 5), params.get("lean_run_max", 9), params.get("seed", 0)
    sizes = [(a, b) for a in range(1, side + 1) for b in range(1, side + 1)]
    run_sizes = [s for s in sizes if s[0] * s[1] <= run_max]
    direct_sizes = [s for s in run_sizes if s[0] * s[1] <= DIRECT_MAX]
    try:
        rows = fe.run(ctx, lean_body(sizes, run_sizes, direct_sizes))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    data = {s: {"sites": [], "ops": [], "outs": {}} for s in sizes}
    for row in rows:
        tag, a, b = row[0], int(row[1]), int(row[2])
        d = data.get((a, b))
        if d is None:
            continue
        if tag == "PCARD":
            d["card"] = (int(row[3]), int(row[4]))
        elif tag == "PSITE":
            d["sites"].append((tuple(map(int, row[3:6])), int(row[6])))
        elif tag == "POP":
            d["ops"].append((row[4], tuple(map(int, row[5:8]))))
        elif tag == "POUT":
            d["outs"][int(row[3])] = tuple(map(int, row[4:7]))
        elif tag == "PRUN":
            d["run"] = (row[3], row[4])
        elif tag == "PDIRECT":
            d["direct"] = row[3]
    rows_out, bad = [], []
    for a, b in sizes:
        problems, info = check_size(a, b, data[a, b], seed)
        rows_out.append(info | {"ok": not problems})
        if problems:
            bad.append({"a": a, "b": b, "problems": problems[:4]})
    ev = {"sizes": rows_out, "branches": ["all outcomes 0", "all outcomes 1", "random outcomes"], "seed": seed,
          "lean_runs": len(run_sizes), "lean_direct_runs": len(direct_sizes), "failures": bad[:10]}
    if bad:
        return Result("fail", summary=f"{bad[0]['problems'][0]} (a = {bad[0]['a']}, b = {bad[0]['b']}; "
                                      f"{len(bad)} size(s) fail)", evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"For all {len(sizes)} sizes with a, b ≤ {side}, the protocol's operations, simulated as local Cliffords "
        f"and Z measurements (all outcomes 0, all 1, random), leave exactly the a × b cluster state on the outputs "
        f"up to Pauli corrections; each patch has exactly 4ab sites and every honeycomb site in its convex hull; "
        f"Lean's own run agrees for the {len(run_sizes)} sizes with a·b ≤ {run_max}"))
