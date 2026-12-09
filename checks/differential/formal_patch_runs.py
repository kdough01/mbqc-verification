"""
differential/formal_patch_runs — Lean's PatchProtocol.run does what the operations do to the patch's graph state, and fails exactly when an operation targets a site that is not there.

What it checks
    That GraphState.source, POp.step and PatchProtocol.run (formal/MBQCSpec/LatticePatch.lean), evaluated by
    Lean, follow the physics: the initial graph is the honeycomb's induced graph on the patch; each local
    complementation and Pauli-Z measurement acts as the physical operation does; and a run is refused (none) exactly
    when an operation targets a site outside the patch or one already measured. Cases are random, not the OP1
    protocol, so a pass is about the definitions themselves.

How it works
    1. Builds `runs` random cases (seeded): a patch of 1 to 10 sites in a small window, and 1 to 6 operations, each
       a local complementation or a Z measurement of a random site, sometimes one outside the patch or already
       measured.
    2. Lean evaluates PatchProtocol.run hexagonal on each (checks/differential/_formal_eval.py) and prints the
       final graph or none.
    3. Independently, the patch's graph state is prepared from the honeycomb's Euclidean bonds, the operations are
       applied in a Stim simulation (checks/_shared/graph_states.py) twice, with every measurement outcome 0 and
       then 1, and the result is compared with Lean's: none in the same cases, otherwise the same graph and a
       quantum state equal to its graph state up to Pauli corrections.

Parameters
    runs    random cases (default 400)
    seed    default 0

Passes when
    Every case agrees, and both refused and completed runs occur.

Fails when
    Any case differs (the first ones are recorded), or Lean is unavailable (error).

Grants
    tested (faithfulness) for the patch protocol.

Example
    - test: differential/formal_patch_runs
      params: {runs: 400}
"""

from __future__ import annotations

import random

from checks._framework import Result
from checks._shared.graph_states import Graph, Physical, honeycomb_adjacent, parse_dump

from . import _formal_eval as fe

PARAMS = {"runs": {"type": "integer", "minimum": 1, "maximum": 5000}, "seed": {"type": "integer"}}
REQUIRED = []


def make_cases(runs: int, seed: int):
    r = random.Random(seed)
    W = fe.window(2)
    cases = []
    for _ in range(runs):
        start = r.choice(W)
        patch = {start}
        while len(patch) < r.randint(1, 10):          # grow a connected-ish patch from bonds, sometimes jump
            grow = [q for p in patch for q in W if q not in patch and (honeycomb_adjacent(p, q) or r.random() < .02)]
            if not grow:
                break
            patch.add(r.choice(grow))
        patch = sorted(patch)
        ops = []
        for _ in range(r.randint(1, 6)):
            target = r.choice(W) if r.random() < 0.08 else r.choice(patch)
            ops.append(("lc" if r.random() < 0.6 else "z", target))
        cases.append((patch, ops))
    return cases


def lean_body(cases) -> str:
    def site(p):
        return f"({fe.lean_int(p[0])}, {fe.lean_int(p[1])}, {p[2]})"

    def op(o):
        kind, (i, j, s) = o
        return f"({0 if kind == 'lc' else 1}, {fe.lean_int(i)}, {fe.lean_int(j)}, {s})"

    def case(c):
        patch, ops = c
        return f"({fe.lean_list(patch, site)}, {fe.lean_list(ops, op)})"
    return f"""
def runCases : List (List (ℤ × ℤ × ℕ) × List (ℕ × ℤ × ℤ × ℕ)) :=
  {fe.lean_list(cases, case)}

#eval show IO Unit from do
  let mut k := 0
  for (ps, os) in runCases do
    let sites : List Site := ps.map fun (i, j, s) => site i j s
    let P : PatchProtocol := ⟨sites.toFinset, os.map fun (t, i, j, s) =>
      if t = 0 then POp.lc (site i j s) else POp.measureZ (site i j s)⟩
    for p in sites do
      say (["NAME", toString k] ++ siteStr p ++ [toString (name p)])
    match P.run hexagonal with
    | none => say ["RUN", toString k, "none"]
    | some G => say ["RUN", toString k, dump G (sites.map name)]
    k := k + 1
"""


def simulate(patch, ops, names, outcome: bool):
    """(None if refused, else (graph, physical state agrees)) for the case, independently of Lean."""
    g = Graph([names[p] for p in patch],
              [(names[p], names[q]) for p in patch for q in patch if p < q and honeycomb_adjacent(p, q)])
    phys = Physical(g)
    for kind, target in ops:
        v = names.get(target)
        if v is None or v not in phys.graph.adj:
            return None
        if kind == "lc":
            phys.lc(v)
        else:
            phys.measure_z(v, outcome=outcome)
    return phys.graph, phys.matches()


def run(node, params, ctx):
    runs, seed = params.get("runs", 400), params.get("seed", 0)
    cases = make_cases(runs, seed)
    try:
        rows = fe.run(ctx, lean_body(cases))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    names: dict[int, dict] = {}
    results: dict[int, str] = {}
    for row in rows:
        if row[0] == "NAME":
            names.setdefault(int(row[1]), {})[tuple(map(int, row[2:5]))] = int(row[5])
        elif row[0] == "RUN":
            results[int(row[1])] = row[2]
    bad, refused, completed = [], 0, 0
    for k, (patch, ops) in enumerate(cases):
        lean = results.get(k)
        nm = names.get(k, {})
        problem = None
        if lean is None or set(nm) != set(patch):
            problem = "Lean printed no result"
        elif len(set(nm.values())) != len(nm):
            problem = "two sites got the same name"
        else:
            sims = [simulate(patch, ops, nm, outcome) for outcome in (False, True)]
            if sims[0] is None:
                refused += 1
                if lean != "none":
                    problem = "Lean ran a protocol that targets a missing site"
            else:
                completed += 1
                if lean == "none":
                    problem = "Lean refused a valid protocol"
                elif not all(s[1] for s in sims):
                    problem = "the simulated state is not the tracked graph state"
                elif not all(parse_dump(lean).same_as(s[0]) for s in sims):
                    problem = "Lean's final graph differs from the operations' result"
        if problem and len(bad) < 10:
            bad.append({"case": k, "problem": problem, "patch": [list(p) for p in patch],
                        "ops": [[o, list(t)] for o, t in ops], "lean": lean})
    ev = {"runs": runs, "seed": seed, "completed": completed, "refused": refused, "disagreements": bad}
    if bad:
        return Result("fail", summary=f"{bad[0]['problem']} (case {bad[0]['case']}; {len(bad)} shown)", evidence=ev)
    if not completed or not refused:
        return Result("fail", summary="the cases did not exercise both completed and refused runs", evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"Lean's PatchProtocol.run agrees with the simulated operations on all {runs} random patches and operation "
        f"sequences: {completed} completed with the same final graph (state checked for both measurement outcomes), "
        f"{refused} refused exactly because an operation targets a missing site"))
