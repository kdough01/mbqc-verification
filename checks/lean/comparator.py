"""
lean/comparator — a separate Lean project proves a frozen challenge statement, checked by DeepMind's comparator.

What it checks
    That the solution module of a Comparator challenge in a separate Lake project (formal/ by default: Lean 4.35
    with Mathlib, Physlib and google-deepmind/formal-quantum-computation) proves exactly the theorems of the
    frozen challenge module, with the challenge's `sorry` definitions filled in, from the standard axioms only.
    The challenge statement and the definitions it uses (formal/MBQCSpec) are what a person has to read: a pass
    says the statement holds, not that it says what the paper means.

How it works
    1. Reads the challenge configuration (formal/MBQCChallenges/ChallengeJsons/...json) and refuses one that
       permits non-standard axioms, allows disproofs, lists no theorem, or has no separate solution module.
    2. `lake build MBQCSpec MBQCChallenges` and `lake build <solution_module>` in the project (checks/lean/_formal.py).
    3. `#print axioms` on every listed theorem, imported from the solution module: only propext, Quot.sound and
       Classical.choice may appear (no sorryAx).
    4. Each fact in `facts` (a proposition about the filled-in definitions, such as `∀ a b : ℕ, cost a b = 4 * a * b`)
       is proved by `intros; rfl` in a file that imports the solution module, so a bound stated through a hole is
       tied to its value.
    5. `lake comparator --config <config>`: exports the challenge and the solution, replays the solution in the
       kernel, and checks that each listed theorem has exactly the challenge's statement. It runs in a bubblewrap
       sandbox where one can start; otherwise with --inadvisably-no-sandbox, and the evidence says which.

Parameters
    config    the challenge configuration, relative to the project (required)
    solution  the Lean module that proves it (default: the configuration's solution_module). Give each further proof
              of the same statement its own module and its own named check (`name: lean-2`, ...): the comparator
              holds every one to the identical frozen statement
    approach  optional one-line description of how this proof goes, shown with the node's proofs
    project   the Lake project's directory, relative to the repository root (default: formal)
    facts     optional list of Lean propositions that must hold by `rfl` once the solution's definitions are in

Passes when
    The configuration is strict, everything builds, every theorem rests on standard axioms only, and the
    comparator prints "Your solution is okay!".

Fails when
    A theorem is missing from the axiom report or uses sorry or another axiom, a fact does not hold by rfl, the
    comparator rejects the solution, or the configuration is too permissive. A failure means "not shown", never "refuted".

Grants
    proved.

Cost
    The first run fetches Mathlib's prebuilt build for the project's toolchain and builds the solution: a few
    minutes; the comparator replay adds about half a minute per challenge.

Notes
    List the project's Lean files in the node's `code:` so that editing them makes this evidence stale (the
    input hash of lean checks covers lean/, not formal/).

Example
    - test: lean/comparator
      params:
        config: MBQCChallenges/ChallengeJsons/Universality/ClusterFromHexagonal.json
        facts: ["∀ a b : ℕ, GraphState.ClusterFromHexagonal.cost a b = 4 * a * b"]
"""

from __future__ import annotations

from checks._framework import Result
from checks._shared.lean import STANDARD_AXIOMS, LeanUnavailable

from . import _formal

PARAMS = {
    "config": {"type": "string", "pattern": "^[A-Za-z0-9_./-]+\\.json$"},
    "project": {"type": "string", "pattern": "^[A-Za-z0-9_-]+$"},
    "facts": {"type": "array", "items": {"type": "string", "minLength": 3}},
    "solution": {"type": "string", "pattern": "^[A-Z][A-Za-z0-9_]*(\\.[A-Za-z0-9_]+)+$"},
    "approach": {"type": "string", "minLength": 3},
}
REQUIRED = ["config"]


def run(node, params, ctx) -> Result:
    project = params.get("project", "formal")
    config = params["config"]
    try:
        root = _formal.project_dir(ctx, project)
        cfg = _formal.read_config(root, config)
    except (FileNotFoundError, ValueError) as e:
        return Result("error", summary=str(e))
    if params.get("solution"):
        cfg["solution_module"] = params["solution"]
    ev = {"project": project, "config": config, "challenge_module": cfg["challenge_module"],
          "solution_module": cfg["solution_module"], "theorems": cfg["theorem_names"],
          "definitions": cfg.get("definition_names", []), "pins": _formal.pins(root),
          "solution_file": _formal.module_file(root, project, cfg["solution_module"]), "approach": params.get("approach")}
    problems = _formal.config_problems(cfg)
    if problems:
        return Result("fail", summary="; ".join(problems), evidence=ev)

    try:
        for target in ("MBQCSpec", "MBQCChallenges", cfg["solution_module"]):
            b = _formal.build(ctx, root, target)
            if not b["ok"]:
                return Result("fail", summary=f"lake build {target} failed", evidence=ev | {"build_log": b["log"]})
        axioms = _formal.print_axioms(root, cfg["solution_module"], cfg["theorem_names"])
    except LeanUnavailable as e:
        return Result("error", summary=str(e), evidence=ev)
    except RuntimeError as e:
        return Result("fail", summary=str(e).splitlines()[0], evidence=ev | {"log": str(e)[-3000:]})
    ev["axioms"] = axioms
    missing = [t for t, a in axioms.items() if a is None]
    if missing:
        return Result("fail", summary="no axiom report for " + ", ".join(missing), evidence=ev)
    if any("sorryAx" in a for a in axioms.values()):
        return Result("fail", summary="the proof uses sorry", evidence=ev)
    extra = sorted({x for a in axioms.values() for x in a} - STANDARD_AXIOMS)
    if extra:
        return Result("fail", summary="non-standard axioms: " + ", ".join(extra), evidence=ev)

    facts = params.get("facts", [])
    if facts:
        try:
            wrong = _formal.check_facts(root, cfg["solution_module"], facts)
        except LeanUnavailable as e:
            return Result("error", summary=str(e), evidence=ev)
        ev["facts"] = facts
        if wrong:
            return Result("fail", summary="does not hold by rfl: " + "; ".join(wrong), evidence=ev)

    try:
        ok, sandboxed, out = _formal.comparator(root, config, cfg["solution_module"])
    except LeanUnavailable as e:
        return Result("error", summary=str(e), evidence=ev)
    ev |= {"sandboxed": sandboxed, "comparator_tail": out[-1500:]}
    if not ok:
        return Result("fail", summary="the comparator rejected the solution", evidence=ev)
    used = sorted({x for a in axioms.values() for x in a})
    return Result("pass", "proved", "all values in the statement", evidence=ev,
                  summary=(f"{len(axioms)} theorem(s) match the frozen statement (lake comparator"
                           f"{'' if sandboxed else ', unsandboxed'}); axioms: {', '.join(used) or 'none'}"))
