"""
equivalence/implies_original — a tighter variant's statement provably implies the theorem it tightens.

What it checks
    That a variant proposed as a stronger version of a theorem (a node with a variant_of edge, made by a tighten
    proposal) really is stronger: a declaration `proof` proves stmt(variant) → stmt(original), where stmt(X) is
    the type of X. Without this, a "tighter" bound could be a different claim altogether.

How it works
    1. Builds the Lean project and runs the Lean script in this file (LEAN_SCRIPT, written to a temporary file and
       run with `lake env lean`) on the request `implies <lean_decl> <original> <proof>`. It is kept apart from
       lean/scripts/Inspect.lean, so a problem in one cannot affect the other checks, and it is hashed into this
       check's evidence with the rest of this file.
    2. Checks proof's type is exactly type(lean_decl) → type(original) (definitional equality is not accepted).
    3. Checks proof is a theorem from standard axioms only, and that it does not reach the proof of the original
       (with the original proved, the implication would follow trivially).

Parameters
    original    the Lean name of the original theorem's main declaration
    proof       the Lean name of the theorem proving the implication

Passes when
    All three conditions hold.

Fails when
    proof states something other than variant → original exactly, is not a theorem, uses non-standard axioms, or
    reaches the original's proof.

Grants
    tested (faithfulness): the variant is at least as strong as the original. Whether it is strictly stronger is
    what its own statement and the human review say.

Example
    - test: equivalence/implies_original
      name: implies-original
      params: {original: MBQC.Papers.Paper_p_abc.T_theorem_1.counts_add,
               proof: MBQC.Papers.Paper_p_abc.T_theorem_1_tighter1.implies_original}
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from checks._framework import Result
from checks._shared.lean import STANDARD_AXIOMS, LeanUnavailable, _run, build, lake

LEAN_SCRIPT = r'''import MBQC
import Lean

/-!
Check that one statement implies another (the equivalence/implies_original check: a tighter variant of a theorem
must imply the original). Kept apart from Inspect.lean so a problem here cannot affect the other Lean checks.
checks/equivalence/implies_original.py writes this script to a temporary file and runs it with

    MBQC_IMPLIES=<request file> lake env lean Implies.lean

Request lines: `implies <A> <B> <P>`. For each, prints one JSON line: whether P's type is exactly
`type(A) → type(B)` (and whether it is definitionally), P's kind and axioms, and which of A, B its proof reaches
through MBQC code. Using B's proof would make the implication trivial, so the check refuses it.
-/

open Lean Meta Elab Command

def impModuleOf (env : Environment) (n : Name) : String :=
  match env.getModuleIdxFor? n with
  | some idx => (env.header.moduleNames[idx.toNat]!).toString
  | none => ""

def impUsedBy (ci : ConstantInfo) : Array Name :=
  ci.type.getUsedConstants ++ ((ci.value? (allowOpaque := true)).map Expr.getUsedConstants |>.getD #[])

partial def impWalk (env : Environment) (stops : List Name) (todo : List Name) (seen found : NameSet) : NameSet :=
  match todo with
  | [] => found
  | n :: rest =>
    if seen.contains n then impWalk env stops rest seen found
    else
      let seen := seen.insert n
      match stops.find? (· == n) with
      | some p => impWalk env stops rest seen (found.insert p)
      | none =>
        if !(impModuleOf env n).startsWith "MBQC" then impWalk env stops rest seen found
        else match env.find? n with
          | some ci => impWalk env stops ((impUsedBy ci).toList ++ rest) seen found
          | none => impWalk env stops rest seen found

def impKindOf : ConstantInfo → String
  | .thmInfo _ => "theorem" | .defnInfo _ => "def" | .axiomInfo _ => "axiom"
  | .opaqueInfo _ => "opaque" | .inductInfo _ => "inductive" | .ctorInfo _ => "constructor"
  | .recInfo _ => "recursor" | .quotInfo _ => "quot"

/-- Does `p` prove `type(a) → type(b)`, and without reaching the proof of `b` (or of `a`)? -/
def impliesOne (a b p : Name) : CommandElabM Json := do
  let env ← getEnv
  let base := [("implies", toJson #[a.toString, b.toString, p.toString])]
  let some ca := env.find? a | return Json.mkObj (base ++ [("missing", toJson a.toString)])
  let some cb := env.find? b | return Json.mkObj (base ++ [("missing", toJson b.toString)])
  let some cp := env.find? p | return Json.mkObj (base ++ [("missing", toJson p.toString)])
  if !(ca.levelParams.isEmpty && cb.levelParams.isEmpty && cp.levelParams.isEmpty) then
    return Json.mkObj (base ++ [("type_equal", toJson false), ("defeq", toJson false),
      ("note", toJson "universe-polymorphic statements are not supported")])
  let expected := mkForall `h BinderInfo.default ca.type cb.type
  let defeq ← liftTermElabM do
    try Meta.isDefEq cp.type expected catch _ => pure false
  let axioms ← collectAxioms p
  let reaches := impWalk env [a, b] (impUsedBy cp).toList {} {}
  return Json.mkObj (base ++ [("type_equal", toJson (cp.type == expected)), ("defeq", toJson defeq),
    ("kind", toJson (impKindOf cp)), ("axioms", toJson (axioms.map Name.toString)),
    ("uses", toJson (reaches.toList.map Name.toString))])

#eval show CommandElabM Unit from do
  let some path ← IO.getEnv "MBQC_IMPLIES" | throwError "set MBQC_IMPLIES to a request file"
  let lines := ((← IO.FS.readFile path).splitOn "\n").map String.trim |>.filter (· ≠ "")
  let reqs := lines.filterMap fun l =>
    if l.startsWith "implies " then
      match ((l.drop 8).trim.splitOn " ").filter (· ≠ "") with
      | [a, b, p] => some (a.toName, b.toName, p.toName)
      | _ => none
    else none
  for (a, b, p) in reqs do
    IO.println (← impliesOne a b p).compress
'''

PARAMS = {"original": {"type": "string"}, "proof": {"type": "string"}}
REQUIRED = ["original", "proof"]


def applies_to(node):
    return bool(node.lean_decl)


def implies(ctx, a: str, b: str, p: str) -> dict | None:
    key = f"implies:{a}|{b}|{p}"
    if key in ctx.cache:
        return ctx.cache[key]
    built = build(ctx)
    if not built["ok"]:
        raise RuntimeError("lake build failed:\n" + built["log"])
    with tempfile.TemporaryDirectory() as tmp:
        req, script = Path(tmp) / "request.txt", Path(tmp) / "Implies.lean"
        req.write_text(f"implies {a} {b} {p}\n", encoding="utf-8")
        script.write_text(LEAN_SCRIPT, encoding="utf-8")
        os.environ["MBQC_IMPLIES"] = str(req)
        try:
            proc = _run([lake(), "env", "lean", str(script)], ctx.root / "lean", timeout=1800)
        finally:
            os.environ.pop("MBQC_IMPLIES", None)
    if proc.returncode != 0:
        raise RuntimeError("Lean implication check failed:\n" + (proc.stdout + proc.stderr)[-4000:])
    out = None
    for line in proc.stdout.splitlines():
        if line.strip().startswith("{"):
            out = json.loads(line)
    ctx.cache[key] = out
    return out


def run(node, params, ctx):
    original, proof = params["original"], params["proof"]
    try:
        r = implies(ctx, node.lean_decl, original, proof)
    except LeanUnavailable as e:
        return Result("error", summary=str(e))
    if r is None or r.get("missing"):
        return Result("fail", summary=f"{(r or {}).get('missing') or 'a declaration'} not found in the Lean project")
    ev = {"variant": node.lean_decl, "original": original, "proof": proof, "type_equal": r.get("type_equal"),
          "definitionally_equal": r.get("defeq"), "axioms": r.get("axioms"), "uses": r.get("uses"), "note": r.get("note")}
    if not r.get("type_equal"):
        why = " (only definitionally)" if r.get("defeq") else ""
        return Result("fail", summary=f"{proof} does not state {node.lean_decl} → {original} exactly{why}"
                      + (f": {r['note']}" if r.get("note") else ""), evidence=ev)
    if r.get("kind") != "theorem":
        return Result("fail", summary=f"{proof} is a {r.get('kind')}, not a theorem", evidence=ev)
    if set(r.get("axioms") or []) - STANDARD_AXIOMS:
        return Result("fail", summary=f"{proof} uses non-standard axioms: {sorted(set(r['axioms']) - STANDARD_AXIOMS)}",
                      evidence=ev)
    if original in (r.get("uses") or []):
        return Result("fail", summary=f"{proof} reaches the proof of {original}: the implication must follow from "
                                      "the statements", evidence=ev)
    return Result("pass", summary=f"{node.lean_decl} → {original} proved ({proof})", evidence=ev)
