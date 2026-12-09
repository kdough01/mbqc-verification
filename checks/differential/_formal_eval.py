"""
_formal_eval.py — evaluate the formal/ project's own Lean definitions (`#eval`) for the formal_* differential tests.

Each test asks for one export: a short Lean file that imports the solution module, evaluates GraphState.lc,
GraphState.remove, grid, Realizes, hexagonal, pt, source, PatchProtocol.run, ... on the cases the test chose, and
prints one marked, tab-separated line per result. The file is written next to the project (formal/), run with
`lake env lean`, and removed. Results are cached per run by the file's text.

The Lean here only calls the formal/ definitions and prints what they return; it proves nothing and is not trusted
for anything beyond printing. `freeze` re-reads a graph's adjacency on a given vertex list after each step, so that
long protocols do not nest one closure per operation; the export also runs PatchProtocol.run itself, unfrozen, on
small instances, and the test compares the two.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import tempfile
from pathlib import Path

from checks._shared.lean import LeanUnavailable, lake

MARK = "@@MBQCV@@"
MODULE = "MBQCDiscoveries.Universality.ClusterFromHexagonal"

PRELUDE = f"""import {MODULE}

open GraphState

namespace MBQCVerifyExport

def say (fields : List String) : IO Unit := IO.println ("{MARK}" ++ "\\t".intercalate fields)

def nums (l : List ℕ) : String := ",".intercalate (l.map toString)

def mkGraph (vs : List ℕ) (es : List (ℕ × ℕ)) : Graph :=
  ⟨vs.toFinset, fun x y => es.any fun e => (e.1 == x && e.2 == y) || (e.1 == y && e.2 == x)⟩

def dump (G : Graph) (vs : List ℕ) : String :=
  let alive := vs.filter fun v => decide (v ∈ G.alive)
  let es := alive.flatMap fun x => alive.filterMap fun y =>
    if decide (x < y) && G.adj x y then some s!"{{x}}-{{y}}" else none
  nums alive ++ "|" ++ ";".intercalate es

def freeze (G : Graph) (vs : List ℕ) : Graph :=
  let alive := vs.filter fun v => decide (v ∈ G.alive)
  let es := alive.flatMap fun x => alive.filterMap fun y => if G.adj x y then some (x, y) else none
  ⟨G.alive, fun x y => es.contains (x, y)⟩

def site (i j : ℤ) (s : ℕ) : Site := (i, j, if s = 0 then (0 : Fin 2) else 1)

def siteStr (p : Site) : List String := [toString p.1, toString p.2.1, toString p.2.2.val]

instance (G : Graph) (n : ℕ) (T : ℕ → ℕ → Bool) (o : ℕ → ℕ) : Decidable (Realizes G n T o) := by
  unfold Realizes; infer_instance

def runFrozen (vs : List ℕ) : Graph → List POp → Option Graph
  | G, [] => some G
  | G, op :: ops => match op.step G with
    | none => none
    | some G' => runFrozen vs (freeze G' vs) ops

def opStr : POp → List String
  | .lc p => "lc" :: siteStr p ++ [toString (name p)]
  | .measureZ p => "z" :: siteStr p ++ [toString (name p)]

"""


def lean_list(items, fmt) -> str:
    return "[" + ", ".join(fmt(x) for x in items) + "]"


def lean_int(x: int) -> str:
    return f"({x} : ℤ)" if x < 0 else str(x)


def run(ctx, body: str, project: str = "formal", timeout: int = 3600) -> list[list[str]]:
    """Evaluate PRELUDE + body in the project; the marked lines, split on tabs."""
    src = PRELUDE + body + "\nend MBQCVerifyExport\n"
    key = ("formal_eval", project, hashlib.sha256(src.encode()).hexdigest())
    if key in ctx.cache:
        return ctx.cache[key]
    root = ctx.root / project
    if not (root / "lakefile.toml").exists():
        raise FileNotFoundError(f"{project}/ is not a Lake project")
    with tempfile.NamedTemporaryFile("w", suffix=".lean", dir=root, delete=False, encoding="utf-8") as f:
        f.write(src)
        tmp = Path(f.name)
    try:
        p = subprocess.run([lake(), "env", "lean", tmp.name], cwd=root, capture_output=True, text=True,
                           timeout=timeout, env=dict(os.environ, ELAN_NO_OVERRIDE_NOTICE="1"))
    finally:
        tmp.unlink(missing_ok=True)
    out = p.stdout + p.stderr
    if p.returncode != 0 or ": error" in out:
        head = out[:2000] if len(out) > 4000 else out
        raise RuntimeError("the Lean export failed:\n" + head + ("\n...\n" + out[-2000:] if len(out) > 4000 else ""))
    rows = [line[line.index(MARK) + len(MARK):].split("\t") for line in out.splitlines() if MARK in line]
    ctx.cache[key] = rows
    return rows


def window(radius: int) -> list[tuple[int, int, int]]:
    """The sites (i, j, s) with |i|, |j| <= radius."""
    return [(i, j, s) for i in range(-radius, radius + 1) for j in range(-radius, radius + 1) for s in (0, 1)]


def lattice_body(radius: int) -> str:
    """Lean's name, pt and hexagonal adjacency on the window (formal_lattice and formal_coordinates share it)."""
    return f"""
def window : List Site :=
  (List.range (2 * {radius} + 1)).flatMap fun i => (List.range (2 * {radius} + 1)).flatMap fun j =>
    [site ((i : ℤ) - {radius}) ((j : ℤ) - {radius}) 0, site ((i : ℤ) - {radius}) ((j : ℤ) - {radius}) 1]

#eval show IO Unit from do
  for p in window do
    say (["SITE"] ++ siteStr p ++ [toString (name p), toString (pt p).1, toString (pt p).2])
  for p in window do
    for q in window do
      if hexagonal.adj p q then say (["ADJ"] ++ siteStr p ++ siteStr q)
"""


__all__ = ["LeanUnavailable", "MODULE", "lattice_body", "lean_int", "lean_list", "run", "window"]
