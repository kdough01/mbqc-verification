"""
differential/formal_realizes — Lean's Realizes accepts exactly the graphs that hold the target on the outputs and nothing else.

What it checks
    That GraphState.Realizes (formal/MBQCSpec/GraphState.lean), decided by Lean, is true exactly when the output
    labels are distinct, the qubits still present are exactly the outputs, and the edges between outputs are
    exactly the target's. Cases are built to hold, and to fail in one way each: a missing edge, an extra edge, an
    extra qubit left unmeasured, a missing output, two outputs on one qubit, a permuted output map. A pass says
    the theorem's "leaves exactly the a × b cluster state" means what it says on every case tried.

How it works
    1. Builds `cases_per_kind` random cases of each kind (targets on 1 to 5 vertices, labels spread over 0..40,
       seeded) and computes the expected answer with an independent implementation of the three conditions.
    2. Lean decides Realizes on each case (checks/differential/_formal_eval.py) and prints true or false.
    3. Compares Lean's answer with the expected one.

Parameters
    cases_per_kind   cases of each kind (default 30)
    seed             default 0

Passes when
    Lean's answer equals the expected one on every case, and both answers occur.

Fails when
    Any case differs (the first ones are recorded), or Lean is unavailable (error).

Grants
    tested (faithfulness) for Realizes.

Example
    - test: differential/formal_realizes
      params: {cases_per_kind: 30}
"""

from __future__ import annotations

import itertools
import random

from checks._framework import Result

from . import _formal_eval as fe

PARAMS = {"cases_per_kind": {"type": "integer", "minimum": 1, "maximum": 300}, "seed": {"type": "integer"}}
REQUIRED = []

KINDS = ("holds", "missing_edge", "extra_edge", "extra_alive", "missing_output", "shared_output", "permuted")


def expected(alive, edges, n, target, outs) -> bool:
    """The three conditions of Realizes, written out independently."""
    if len(set(outs[:n])) != n:
        return False
    if set(alive) != set(outs[:n]):
        return False
    have = {frozenset(e) for e in edges}
    want = {frozenset(e) for e in target}
    for i, j in itertools.combinations(range(n), 2):
        if (frozenset((outs[i], outs[j])) in have) != (frozenset((i, j)) in want):
            return False
    return True


def make_case(kind: str, r: random.Random):
    n = r.randint(2 if kind in ("missing_edge", "extra_edge", "shared_output", "permuted") else 1, 5)
    target = [p for p in itertools.combinations(range(n), 2) if r.random() < 0.5]
    if kind == "missing_edge" and not target:
        target = [(0, 1)]
    if kind == "extra_edge" and len(target) == n * (n - 1) // 2:
        target = target[1:]
    outs = r.sample(range(41), n)
    alive = list(outs)
    edges = [(outs[i], outs[j]) for i, j in target]
    if kind == "missing_edge":
        edges.pop(r.randrange(len(edges)))
    elif kind == "extra_edge":
        absent = [(outs[i], outs[j]) for i, j in itertools.combinations(range(n), 2) if (i, j) not in target]
        edges.append(r.choice(absent))
    elif kind == "extra_alive":
        extra = r.choice([x for x in range(41) if x not in outs])
        alive.append(extra)
        if r.random() < 0.5:
            edges.append((extra, outs[0]))
    elif kind == "missing_output":
        alive.remove(outs[-1])
        edges = [e for e in edges if outs[-1] not in e]
    elif kind == "shared_output":
        outs[-1] = outs[0]
        alive = sorted(set(outs))
        edges = [(a, b) for a, b in edges if a != b and a in alive and b in alive]
    elif kind == "permuted":
        perm = list(range(n))
        while perm == list(range(n)):
            r.shuffle(perm)
        outs = [outs[perm[i]] for i in range(n)]
    r.shuffle(alive)
    return alive, edges, n, target, outs


def lean_body(cases) -> str:
    def case(c):
        alive, edges, n, target, outs = c
        pairs = lambda es: fe.lean_list(es, lambda e: f"({e[0]}, {e[1]})")
        return f"({fe.lean_list(alive, str)}, {pairs(edges)}, {n}, {pairs(target)}, {fe.lean_list(outs, str)})"
    return f"""
def realizesCases : List (List ℕ × List (ℕ × ℕ) × ℕ × List (ℕ × ℕ) × List ℕ) :=
  {fe.lean_list(cases, case)}

#eval show IO Unit from do
  let mut k := 0
  for (vs, es, n, ts, os) in realizesCases do
    let T : ℕ → ℕ → Bool := fun i j => ts.any fun e => (e.1 == i && e.2 == j) || (e.1 == j && e.2 == i)
    say ["REAL", toString k, toString (decide (Realizes (mkGraph vs es) n T (fun i => os.getD i 0)))]
    k := k + 1
"""


def run(node, params, ctx):
    per, seed = params.get("cases_per_kind", 30), params.get("seed", 0)
    r = random.Random(seed)
    cases = [(kind, make_case(kind, r)) for kind in KINDS for _ in range(per)]
    try:
        rows = fe.run(ctx, lean_body([c for _, c in cases]))
    except fe.LeanUnavailable as e:
        return Result("error", summary=str(e))
    except (RuntimeError, FileNotFoundError) as e:
        return Result("error", summary=str(e).splitlines()[0], evidence={"log": str(e)[-3000:]})
    got = {int(row[1]): row[2] == "true" for row in rows if row[0] == "REAL"}
    bad, tally = [], {}
    for k, (kind, c) in enumerate(cases):
        want = expected(*c)
        t = tally.setdefault(kind, {"cases": 0, "true": 0})
        t["cases"] += 1
        t["true"] += want
        if got.get(k) is not want:
            alive, edges, n, target, outs = c
            bad.append({"kind": kind, "lean": got.get(k), "expected": want, "alive": alive, "edges": edges, "n": n,
                        "target": target, "outs": outs})
    ev = {"cases": len(cases), "by_kind": tally, "seed": seed, "disagreements": bad[:10]}
    trues = sum(t["true"] for t in tally.values())
    if bad:
        return Result("fail", summary=f"Lean's Realizes differs from the definition on {len(bad)} case(s) "
                                      f"(first: {bad[0]['kind']})", evidence=ev)
    if trues in (0, len(cases)):
        return Result("fail", summary="the cases did not exercise both answers", evidence=ev)
    return Result("pass", evidence=ev, summary=(
        f"Lean's Realizes agrees with the three conditions on all {len(cases)} cases: {trues} that hold and "
        f"{len(cases) - trues} that fail by a missing or extra edge, an extra or missing qubit, a shared output or a "
        f"permuted output map"))
