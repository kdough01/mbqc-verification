"""
differential/formal_graph_rules — Lean's lc and remove do what a local complementation and a Pauli-Z measurement do to a graph state.

What it checks
    That GraphState.lc and GraphState.remove (formal/MBQCSpec/GraphState.lean), evaluated by Lean, give the graph
    of the quantum state that the physical operations produce: for lc v, the state after the local Clifford
    exp(-i pi/4 X_v) prod_{w in N(v)} exp(i pi/4 Z_w) is exactly the graph state of Lean's lc v G (every stabilizer
    +1); for remove v, after a Pauli-Z measurement of v the other qubits are in the graph state of Lean's remove v G
    up to Pauli corrections, for both measurement outcomes. A pass says Lean's two rules are the physics on every
    case tried; it does not test Pauli-X or Pauli-Y measurements, which the Lean model builds from these two.

How it works
    1. Cases: every graph on 0..max_vertices vertices (all edge sets) and every vertex v, plus `random_graphs`
       random graphs on 6..8 vertices (edge probability 1/2, seeded), every vertex.
    2. Lean evaluates lc v G and remove v G on each case and prints the resulting graphs
       (checks/differential/_formal_eval.py).
    3. A Stim stabilizer simulation (checks/_shared/graph_states.py) prepares |G>, applies the local Clifford (or
       measures v with the outcome forced to 0, then to 1) and compares the state with the graph state of Lean's
       result through n independent stabilizer generators.

Parameters
    max_vertices    all graphs up to this many vertices (default 5: 1,100 graphs, 5,405 cases)
    random_graphs   random graphs on 6 to 8 vertices (default 200)
    seed            for the random graphs (default 0)

Passes when
    Every case agrees: lc exactly, remove up to Pauli corrections for both outcomes.

Fails when
    Any case differs (the first ones are recorded), or Lean is unavailable (error).

Grants
    tested (faithfulness) for the graph rules.

Example
    - test: differential/formal_graph_rules
      params: {max_vertices: 5, random_graphs: 200}
"""

from __future__ import annotations

import random

from checks._framework import Result
from checks._shared.graph_states import Physical, graph_from_mask, parse_dump

from . import _formal_eval as fe

PARAMS = {
    "max_vertices": {"type": "integer", "minimum": 1, "maximum": 6},
    "random_graphs": {"type": "integer", "minimum": 0, "maximum": 2000},
    "seed": {"type": "integer"},
}
REQUIRED = []


def cases(max_vertices: int, random_graphs: int, seed: int) -> list[tuple[int, int]]:
    out = [(n, m) for n in range(max_vertices + 1) for m in range(2 ** (n * (n - 1) // 2))]
    r = random.Random(seed)
    for _ in range(random_graphs):
        n = r.randint(6, 8)
        out.append((n, r.getrandbits(n * (n - 1) // 2)))
    return out


def lean_body(max_vertices: int, extra: list[tuple[int, int]]) -> str:
    return f"""
def pairsOf (n : ℕ) : List (ℕ × ℕ) :=
  (List.range n).flatMap fun i => (List.range n).filterMap fun j => if i < j then some (i, j) else none

def graphOf (n mask : ℕ) : Graph :=
  let ps := pairsOf n
  mkGraph (List.range n) ((List.range ps.length).filterMap fun k => if mask.testBit k then ps[k]? else none)

def ruleCases : List (ℕ × ℕ) :=
  ((List.range ({max_vertices} + 1)).flatMap fun n => (List.range (2 ^ (pairsOf n).length)).map fun m => (n, m)) ++
    {fe.lean_list(extra, lambda c: f"({c[0]}, {c[1]})")}

#eval show IO Unit from do
  for (n, m) in ruleCases do
    let G := graphOf n m
    for v in List.range n do
      say ["RULE", toString n, toString m, toString v, dump (lc v G) (List.range n), dump (remove v G) (List.range n)]
"""


def run(node, params, ctx):
    max_v, n_random, seed = params.get("max_vertices", 5), params.get("random_graphs", 200), params.get("seed", 0)
    todo = cases(max_v, n_random, seed)
    try:
        rows = fe.run(ctx, lean_body(max_v, todo[len(cases(max_v, 0, seed)):]))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    got = {(int(r[1]), int(r[2]), int(r[3])): (r[4], r[5]) for r in rows if r[0] == "RULE"}
    expected = {(n, m, v) for n, m in todo for v in range(n)}
    missing = sorted(expected - set(got))
    bad, checked = [], 0
    for (n, m, v) in sorted(expected & set(got)):
        g = graph_from_mask(n, m)
        lean_lc, lean_rm = parse_dump(got[n, m, v][0]), parse_dump(got[n, m, v][1])
        phys = Physical(g)
        phys.lc(v)
        ok_lc = phys.matches(lean_lc, exact=True)
        ok_rm = True
        for outcome in (False, True):
            phys = Physical(g)
            phys.measure_z(v, outcome=outcome)
            ok_rm &= phys.matches(lean_rm)
        checked += 1
        if not (ok_lc and ok_rm) and len(bad) < 10:
            bad.append({"n": n, "mask": m, "v": v, "lc_agrees": ok_lc, "remove_agrees": ok_rm,
                        "lean_lc": got[n, m, v][0], "lean_remove": got[n, m, v][1]})
    graphs = len(todo)
    ev = {"graphs": graphs, "cases": checked, "max_vertices": max_v, "random_graphs": n_random, "seed": seed,
          "outcomes_per_measurement": [0, 1], "disagreements": bad, "missing": [list(k) for k in missing[:10]]}
    if missing:
        return Result("fail", summary=f"Lean printed no result for {len(missing)} case(s)", evidence=ev)
    if bad:
        return Result("fail", summary=f"Lean's rules differ from the physical operations (first: graph {bad[0]['n']}"
                                      f"/{bad[0]['mask']}, vertex {bad[0]['v']})", evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"Lean's lc and remove match the simulated local Clifford and Pauli-Z measurement on {checked:,} cases: "
        f"every graph on up to {max_v} vertices and {n_random} random graphs on 6-8 vertices, every vertex; lc "
        f"exactly, remove up to Pauli corrections for both outcomes"))
