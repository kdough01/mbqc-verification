"""
proposals.py — the verifier's side of a proposal: describe open theorems, give feedback, apply what passes.

    dagtool open-theorems [--json] [--count] [--node ID]   what is open, and what a proposal for it must look like
    dagtool proof-targets [--json] [--node ID]             formalized theorems that can take another Lean proof
    dagtool feedback --proposal DIR                        run every check on a proposal without changing anything
    dagtool feedback --node ID --results-root DIR          a node's reproduction checks against candidate results
    dagtool apply-proposals DIR [--report F]               apply the proposals that pass (used by the proposals gate)
    dagtool proposal-paths < CHANGED_FILES                 which changed paths a proposal may touch
    dagtool lean-check FILE                                scan and compile one Lean file under lean/MBQC/Papers/
    dagtool bound-targets [--json] [--node ID]             theorems that can get a bound record (no Lean needed)
    dagtool improve-targets [--json] [--node ID]           bound records that hold and can be improved

The verifier contains no model and calls none. Proposals are written elsewhere (by people or by tools in other
repositories, such as the Quantum Genesis dashboard) and reach the verifier as data:

    proposals/<node id>/proposal.json   outcome, Lean declaration, witness, dependency edges, notes
    proposals/<node id>/theorem.lean    the statement, its proof and a witness, in the node's own namespace
    proposals/<node id>/attempts.json   optional: every attempt the proposer made and why (kept as a record)
    proposals/<node id>/suite.json      required for a formalization: claim type and proposed checks (suites.py)
    proposals/<node id>/checks.py       optional: predicates the suite's finite/refuter checks call (scanned)

A tighten proposal states a stronger version of a formalized theorem as a new node, `<theorem id>_tighter<k>`
(`dagtool tighten-targets`): proposal.json gives `variant_of` (the original), `title`, `statement` and
`implies_original`, a theorem proving stmt(new) -> stmt(original). The verifier creates the node with a variant_of
edge, adds the equivalence/implies_original check to the fixed ones, and treats the rest as a formalization.

A proposal with outcome `proof` adds another Lean proof to a theorem that is already formalized. It goes in its
own file and namespace (lean/MBQC/Papers/<paper>/<theorem>/Proof_<k>.lean, <namespace>.Proof_<k>), cannot import
the other proofs, must state the theorem exactly as the main declaration does and must not repeat its proof term
(the lean_proof check). It must say in `approach` what idea the proof uses. The node then records every proof.

A bound proposal (outcome `bound`) records a theorem's quantitative claim without Lean: proposal.json gives `bound`
{quantity, direction, expression, domain, ...} and checks.py defines the quantity the construction achieves and the
bound, as functions of the domain variables. The verifier forms the comparison itself (bound/holds), so the claim is
checked on exactly that finite domain. An `improve` proposal on the latest bound record of a chain
(`dagtool improve-targets`) creates `<root>_better<k>` with a variant_of edge: the same quantity, direction and
domain, a bound that holds (bound/holds) and is never worse and somewhere better than the one it improves
(bound/improves, which records the gain). bound/holds checks what the supplied construction achieves; that the
construction is the one the theorem describes is for review, as with any statement.

A reference proposal (outcome `reference`) records a published result the literature agent found for a theorem:
proposal.json gives `reference` {arxiv_id, title, year, relation, quote, statement}. The gate checks the quote against
the paper's arXiv abstract and adds (or extends) the assumption node ref.arxiv_<id>, linked to the theorem by a
variant_of edge, which carries no trust: a baseline to compare with, not a verified result.

What a proposal can and cannot do:
  * It may write one Lean file at the node's own path and propose dependency edges to existing nodes.
  * It proposes a test suite, but the verifier decides it: the fixed Lean checks (lean, vocabulary, nonvacuity) are
    always added, the suite must meet its claim type's minimum and stay within dag/suites/policy.yaml, and expected
    values come only from frozen files or held-out values. `extra_checks` is rejected.
  * The Lean file is scanned first (no axiom, sorry, IO, metaprogramming, imports outside MBQC) and compiled with
    no credentials in the environment.
  * `feedback` runs exactly what `apply-proposals` runs and then restores every file, so a proposer can iterate on
    the verifier's own verdict without being able to change it. A rejected proposal leaves no trace in the DAG.
  * Status still comes only from evidence. Faithfulness stays below human-reviewed until a person approves the
    statement (review workflow), and `vocabulary` fails if the statement uses anything outside the vetted definitions.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path, PurePosixPath

import yaml

from .model import EDGE_KINDS, Dag, Node, load_dag

DONE_TAGS = ("formalized", "not-formalizable", "counterexample-suspected", "unproved", "family")
SPLIT_OUTCOMES = ("split", "no_split", "unsplit")
PART_KINDS = ("resource", "semantic", "error_bound", "lemma")
MAX_PARTS = 12
OUTCOMES = ("formalized", "unproved", "not_formalizable", "counterexample")
PROOF_OUTCOME = "proof"      # another Lean proof of a formalized theorem
PROPOSAL_FILES = ("proposal.json", "theorem.lean", "attempts.json", "suite.json", "checks.py")
SECRET_ENV = ("GITHUB_TOKEN", "GH_TOKEN", "ACTIONS_RUNTIME_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_TOKEN",
              "ACTIONS_ID_TOKEN_REQUEST_URL")
SECRET_PATTERN = re.compile(r"(TOKEN|SECRET|PASSWORD|API_KEY|CREDENTIAL)", re.I)

# What a proposed Lean file may import (dag/suites/policy.yaml lean_imports): Mathlib, pinned in lean/lakefile.lean,
# and the verifier's own modules outside MBQC.Papers.
LEAN_IMPORT_ROOTS = ("MBQC", "Mathlib")
LEAN_LIBRARIES = ("core Lean and Mathlib v4.21.0 (import Mathlib.<module>; its definitions are trusted vocabulary); the "
                  "pattern semantics in MBQC.Defs.Semantics (import MBQC.Defs.Semantics: Bits, QOp, branch, Implements, "
                  "Deterministic, IsIsometry, successProb, jGate, jPattern)")

# Lean constructs a proposed file may not contain: they bypass the kernel, run code at build time,
# or extend the syntax. Proof automation (simp, omega, grind, decide) is fine.
FORBIDDEN_LEAN = [
    (r"\baxiom\b", "declares an axiom"), (r"\bsorry\b", "uses sorry"), (r"\badmit\b", "uses admit"),
    (r"#eval\b|#exit\b|#reduce\b", "runs a command"), (r"\brun_cmd\b|\brun_elab\b|\brun_meta\b", "runs code"),
    (r"\bIO\b", "uses IO"), (r"\bunsafe\b", "is unsafe"), (r"@\[\s*(extern|implemented_by|export)", "replaces code"),
    (r"\b(builtin_)?initialize\b", "runs code at load time"), (r"\bnative_decide\b", "trusts compiled code"),
    (r"^\s*(macro|macro_rules|syntax|elab|elab_rules|declare_syntax_cat|notation|infix[lr]?|prefix|postfix)\b",
     "extends the syntax"),
    (r"set_option\s+debug\.", "changes kernel checking"), (r"\bopaque\b", "declares an opaque constant"),
    (r"\bimplemented_by\b|\bextern\b", "replaces code"),
]



# ------------------------------------------------------------------ naming

def _ident(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", s)


def lean_names(node: Node) -> tuple[str, Path]:
    """(namespace, path) a proposal must use: one module and namespace per paper theorem."""
    paper = node.raw["paper"]
    pmod = "Paper_" + _ident(paper.get("paper_id") or node.id.split(".")[1])
    tmod = "T_" + _ident(node.id.split(".")[-1])
    return f"MBQC.Papers.{pmod}.{tmod}", Path("lean") / "MBQC" / "Papers" / pmod / f"{tmod}.lean"


def proofs_of(node: Node) -> list[dict]:
    """Every Lean proof the node records: the main declaration first, then each lean_proof check."""
    main = next((c.name for c in node.checks if c.kind == "lean"), None)
    if not node.lean_decl or main is None:
        return []
    out = [{"index": 1, "decl": node.lean_decl, "check": main, "approach": None}]
    for c in node.checks:
        if c.kind == "lean_proof":
            out.append({"index": len(out) + 1, "decl": c.params.get("decl"), "check": c.name,
                        "approach": c.params.get("approach"), "added": c.params.get("added")})
    return out


def proof_names(node: Node, index: int) -> tuple[str, Path]:
    """(namespace, path) for the node's proof number `index` (2, 3, ...)."""
    ns, path = lean_names(node)
    return f"{ns}.Proof_{index}", path.with_suffix("") / f"Proof_{index}.lean"


def proof_targets(dag: Dag, only: set[str] | None = None) -> list[Node]:
    """Formalized paper theorems (a main Lean declaration with a lean check) that can take another proof."""
    return sorted((n for n in dag.nodes.values() if (not only or n.id in only) and isinstance(n.raw.get("paper"), dict)
                   and n.lean_decl and any(c.kind == "lean" for c in n.checks)), key=lambda n: n.id)


TIGHTER = "_tighter"


def tighten_targets(dag: Dag, only: set[str] | None = None) -> list[Node]:
    """Formalized paper theorems (not variants themselves) that a stronger variant can be proposed for."""
    return [n for n in proof_targets(dag, only) if TIGHTER not in n.id.rsplit(".", 1)[-1]]


def next_variant_id(dag: Dag, node: Node) -> str:
    k = 1
    while f"{node.id}{TIGHTER}{k}" in dag.nodes:
        k += 1
    return f"{node.id}{TIGHTER}{k}"


def describe_tighten(dag: Dag, node: Node, sources: bool = False) -> dict:
    """What a stronger variant of a formalized theorem must look like: the original (to strengthen and to imply),
    the new node's id, namespace and file, and the formalization format plus the fields a variant adds."""
    from .status import compute
    new_id = next_variant_id(dag, node)
    virtual = Node(id=new_id, kind="theorem", title="", statement="", path=node.path, raw={"paper": node.raw["paper"]})
    ns, path = lean_names(virtual)
    base = describe(dag, node, sources=sources)
    main_file = dag.root / lean_names(node)[1]
    st = compute(dag)[node.id]
    fmt = dict(base["proposal_format"])
    fmt["directory"] = f"proposals/{new_id}/"
    fmt["proposal.json"] = {**fmt["proposal.json"], "node": new_id, "outcome": "formalized", "variant_of": node.id,
                            "title": "short title of the stronger statement",
                            "statement": "the stronger statement, in words, as precise as the original's",
                            "implies_original": f"{ns}.<name>: a theorem of type stmt(lean_decl) -> stmt({node.lean_decl})",
                            "own_definitions": [{"name": f"{ns}.<name>", "meaning": "what it means in the paper"}]}
    return {**base, "node": new_id, "variant_of": node.id, "original_title": node.title,
            "original_faithfulness": st.eff_faith, "original_own_definitions": node.raw.get("own_definitions") or [],
            "original_statement": node.statement.strip(), "original_decl": node.lean_decl,
            "original_truth": st.display_truth, "original_lean_file": lean_names(node)[1].as_posix(),
            "original_lean_source": main_file.read_text(encoding="utf-8") if main_file.exists() else None,
            "namespace": ns, "lean_file": path.as_posix(),
            "checks_run": ["lean", "vocabulary", "nonvacuity", "equivalence/implies_original", "+ the suite's checks"],
            "proposal_format": fmt}


def open_theorems(dag: Dag, only: set[str] | None = None) -> list[Node]:
    """Paper theorems with no checks and no recorded outcome yet."""
    out = []
    for n in dag.nodes.values():
        if only and n.id not in only:
            continue
        if isinstance(n.raw.get("paper"), dict) and not n.checks and not n.lean_decl and not set(n.tags) & set(DONE_TAGS):
            out.append(n)
    return sorted(out, key=lambda n: n.id)


LEAN_SOURCE_DIRS = ("Defs", "Assumptions", "Core", "Transfer")   # the vetted vocabulary and the proved core results
LEAN_SOURCE_CAP = 60_000


def lean_sources(root: Path) -> dict[str, str]:
    """The Lean a proposal builds on, by path: the vetted vocabulary (Defs, Assumptions) and the core and transfer
    results, so a proposer can use their exact names and signatures."""
    out, total = {}, 0
    for d in LEAN_SOURCE_DIRS:
        for f in sorted((root / "lean" / "MBQC" / d).rglob("*.lean")):
            text = f.read_text(encoding="utf-8")
            if total + len(text) > LEAN_SOURCE_CAP:
                return out
            out[f.relative_to(root).as_posix()] = text
            total += len(text)
    return out


def describe(dag: Dag, node: Node, sources: bool = False) -> dict:
    """Everything a proposer needs, as data: the statement, where the Lean must go, the vetted vocabulary and the
    proved results it may build on, and the proposal format. No instructions, only facts about the verifier."""
    from .status import compute
    st = compute(dag)
    ns, path = lean_names(node)

    def row(n: Node) -> dict:
        return {"id": n.id, "kind": n.kind, "truth": st[n.id].eff_truth, "lean": list(n.lean_names),
                "statement": " ".join(n.statement.split())[:800]}
    vocab = [row(n) for n in dag.nodes.values() if n.kind in ("definition", "assumption") and n.lean_names]
    blocks = [row(n) for n in dag.nodes.values() if n.kind in ("core", "transfer", "lemma", "theorem")
              and n.lean_decl and st[n.id].eff_truth in ("proved", "proved_modulo") and n.id != node.id]
    return {
        "node": node.id, "title": node.title, "statement": node.statement.strip(), "paper": node.raw.get("paper"),
        "namespace": ns, "lean_file": path.as_posix(),
        "vocabulary": sorted(vocab, key=lambda r: r["id"]), "building_blocks": sorted(blocks, key=lambda r: r["id"]),
        "checks_run": ["lean", "vocabulary", "nonvacuity", "+ the suite's checks"],
        "suite_policy": _suite_brief(dag.root),
        "proposal_format": {
            "directory": f"proposals/{node.id}/",
            "files": {"proposal.json": "required", "theorem.lean": "required when outcome is formalized",
                      "suite.json": "required when outcome is formalized: {claim_type, checks: [{test, name, params, "
                                    "rationale}]} (test: <type>/<name>, see suite_policy.tests; the older "
                                    "{kind, params} form is also accepted)",
                      "checks.py": "optional: predicates for finite/refuter checks, referenced as checks.py:FUNCTION",
                      "attempts.json": "optional record of every attempt and its rationale"},
            "proposal.json": {"node": node.id, "outcome": list(OUTCOMES), "reason": "text",
                              "lean_decl": f"{ns}.<theorem name>", "witness": f"{ns}.<witness name> or null",
                              "depends_on": [{"node": "<existing node id>", "kind": "uses | assumes | instantiates",
                                              "note": "text"}],
                              "statement_tex": "LaTeX or null", "notes": "text",
                              "own_definitions": [{"name": f"{ns}.<name>", "meaning": "what it means in the paper"}]},
            "lean_forbidden": [why for _, why in FORBIDDEN_LEAN],
        },
        "own_definitions": OWN_DEFINITIONS,
        "lean_libraries": LEAN_LIBRARIES,
        "split": describe_split(dag, node),
        "bound": describe_bound(dag, node),
        **({"lean_sources": lean_sources(dag.root)} if sources else {}),
    }


# What a proposer may do when the vetted vocabulary lacks a concept (also in the brief; part of its fingerprint).
OWN_DEFINITIONS = {
    "allowed": True,
    "rule": "Use the vetted vocabulary wherever it has the concept. When it lacks one, define it yourself inside your "
            "namespace with an ordinary def or structure that says exactly what the paper means (no axiom, opaque or "
            "sorry; nothing that makes the statement trivially true) and list each in proposal.json own_definitions "
            "with its meaning. The vocabulary check then accepts them but grants no faithfulness: the theorem's "
            "truth is judged as usual and its faithfulness stays unreviewed until a person vets those definitions.",
}


def describe_proof(dag: Dag, node: Node, root: Path | None = None) -> dict:
    """What another proof of a formalized theorem must look like: the main declaration and its file (to restate the
    statement exactly), the proofs so far and their approaches (so a new one can use a different idea)."""
    root = root or dag.root
    proofs = proofs_of(node)
    k = len(proofs) + 1
    ns, path = proof_names(node, k)
    main_file = root / lean_names(node)[1]
    return {
        "node": node.id, "title": node.title, "statement": node.statement.strip(), "main_decl": node.lean_decl,
        "main_lean_file": lean_names(node)[1].as_posix(),
        "main_lean_source": main_file.read_text(encoding="utf-8") if main_file.exists() else None,
        "proofs": proofs, "next_index": k, "namespace": ns, "lean_file": path.as_posix(),
        "checks_run": ["lean_proof"],
        "rules": ["state the theorem exactly as the main declaration does (syntactically, not only definitionally)",
                  "a different proof term from every earlier proof", "no imports under MBQC.Papers",
                  "say in approach which idea the proof uses"],
        "proposal_format": {
            "directory": f"proposals/{node.id}/",
            "files": {"proposal.json": "required", "theorem.lean": "required: the proof, in namespace " + ns,
                      "attempts.json": "optional record of every attempt and its rationale"},
            "proposal.json": {"node": node.id, "outcome": PROOF_OUTCOME, "lean_decl": f"{ns}.<theorem name>",
                              "approach": "one line: the idea of this proof", "notes": "text"},
            "lean_forbidden": [why for _, why in FORBIDDEN_LEAN],
        },
    }


def _normalized(text: str) -> str:
    """Lean source without comments, namespace lines or whitespace, to spot a copied proof before compiling."""
    code = re.sub(r"/-.*?-/", "", text, flags=re.S)
    code = re.sub(r"--[^\n]*", "", code)
    code = re.sub(r"^\s*(namespace|end)\b[^\n]*$", "", code, flags=re.M)
    return re.sub(r"\s+", " ", code).strip()


def _suite_brief(root: Path) -> dict:
    """The policy plus what a suite may reference: frozen result files and held-out ids (never their values)."""
    from .suites import load_policy
    frozen = []
    for base in ("experiments", "dag/transcriptions"):
        if (root / base).exists():
            frozen += [p.relative_to(root).as_posix() for p in (root / base).rglob("*.json")
                       if "results" in p.parts or base == "dag/transcriptions"]
    held = sorted(p.stem for p in (root / "dag" / "heldout").glob("*.json")) if (root / "dag" / "heldout").exists() else []
    return {**load_policy(root), "frozen_files": sorted(frozen)[:200], "heldout_ids": held,
            "examples": {
                "finite": {"test": "finite/exhaustive", "name": "small-n", "params": {"predicate": "checks.py:holds",
                           "domain": {"n": {"range": [1, 60]}}}, "rationale": "every n up to 60, exhaustively"},
                "refuter": {"test": "refuter/hypothesis", "name": "random-n", "params": {
                            "predicate": "checks.py:holds", "strategy": {"n": {"integers": [1, 100000]}},
                            "max_examples": 1000}, "rationale": "large n the finite check does not reach"},
                "equivalence": {"test": "equivalence/iff_proof", "name": "restated", "params": {"other": "<ns>.restated",
                                "proof": "<ns>.restated_iff"}, "rationale": "a second, independently written statement"},
                "tool": {"test": "tool/qualtran_cost", "name": "tcount", "params": {"args": {"bloq":
                         "qualtran.bloqs.basic_gates.Toffoli"}, "path": "total_t_count", "expect": {"heldout": "<id>"},
                         "op": "eq", "domain": "one Toffoli"}, "rationale": "an independent count"}},
            "test_docs": {t: {"summary": i.summary, "what": i.sections.get("What it checks", ""),
                              "parameters": i.sections.get("Parameters", "")}
                          for t, i in _tests().items() if t in {x for v in load_policy(root)["tests"].values() for x in v}}}


def _tests():
    from checks._framework import discover
    return discover()


# ---------------------------------------------------------------- checking

def scan_lean(text: str) -> list[str]:
    problems = []
    code = re.sub(r"/-.*?-/", "", text, flags=re.S)
    code = re.sub(r"--[^\n]*", "", code)
    for pat, why in FORBIDDEN_LEAN:
        if re.search(pat, code, flags=re.M):
            problems.append(why)
    for m in re.finditer(r"^\s*import\s+(.+)$", code, flags=re.M):
        for mod in m.group(1).split():
            ok = any(mod == r or mod.startswith(r + ".") for r in LEAN_IMPORT_ROOTS) and not mod.startswith("MBQC.Papers.")
            if not ok:
                problems.append(f"imports {mod} (only Mathlib and existing MBQC modules outside MBQC.Papers)")
    return sorted(set(problems))



def scrubbed_env() -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in SECRET_ENV and not k.startswith("INPUT_") and not SECRET_PATTERN.search(k)}
    env["ELAN_NO_OVERRIDE_NOTICE"] = "1"
    return env


def lean_check(root: Path, file: str) -> tuple[bool, str]:
    """Compile one proposed file with `lake env lean`, after the scan, without any credentials in the environment."""
    from checks._shared.lean import lake
    path = (root / file).resolve()
    papers = (root / "lean" / "MBQC" / "Papers").resolve()
    if papers not in path.parents or path.suffix != ".lean":
        return False, "only files under lean/MBQC/Papers/ can be checked"
    if not path.exists():
        return False, f"{file} does not exist"
    problems = scan_lean(path.read_text(encoding="utf-8"))
    if problems:
        return False, "not allowed in a proposed file: " + "; ".join(problems)
    p = subprocess.run([lake(), "env", "lean", str(path.relative_to(root / "lean"))], cwd=root / "lean",
                       capture_output=True, text=True, timeout=900, env=scrubbed_env())
    out = (p.stdout + p.stderr).strip()
    return p.returncode == 0 and "declaration uses 'sorry'" not in out, out[-6000:] or "ok"


def proposal_paths(paths: list[str]) -> tuple[bool, list[str]]:
    """A pull request carrying proposals may only add or change proposals/<node id>/<one of PROPOSAL_FILES>."""
    bad = []
    for p in paths:
        parts = PurePosixPath(p.strip()).parts
        if not parts:
            continue
        if len(parts) != 3 or parts[0] != "proposals" or parts[2] not in PROPOSAL_FILES \
                or not re.fullmatch(r"[a-z][a-z0-9_]*(\.[A-Za-z0-9_]+)+", parts[1]):
            bad.append(p.strip())
    return not bad, bad


# ------------------------------------------------------------------ apply

def _import_line(lean_file: Path) -> str:
    return "import " + ".".join(lean_file.with_suffix("").parts[1:])


def _set_import(root: Path, lean_file: Path, present: bool) -> None:
    f = root / "lean" / "MBQC.lean"
    lines = f.read_text(encoding="utf-8").splitlines()
    line = _import_line(lean_file)
    lines = [l for l in lines if l.strip() != line] + ([line] if present else [])
    f.write_text("\n".join(lines) + "\n", encoding="utf-8")



def validate_proposal(dag: Dag, node: Node, prop: dict, ns: str) -> list[str]:
    errs = []
    if prop.get("node") not in (None, node.id):
        errs.append(f"proposal.json names node {prop.get('node')!r}, not {node.id}")
    if prop.get("outcome") not in OUTCOMES:
        errs.append(f"unknown outcome {prop.get('outcome')!r}")
    if prop.get("extra_checks"):
        errs.append("a proposal cannot choose checks: the checks for a theorem are fixed by the verifier")
    if prop.get("outcome") != "formalized":
        return errs
    decl = prop.get("lean_decl") or ""
    if not re.fullmatch(re.escape(ns) + r"\.[A-Za-z_][A-Za-z0-9_']*", decl):
        errs.append(f"lean_decl must be {ns}.<name>")
    w = prop.get("witness")
    if w and not re.fullmatch(re.escape(ns) + r"\.[A-Za-z_][A-Za-z0-9_']*", w):
        errs.append(f"witness must be {ns}.<name>")
    for d in prop.get("depends_on") or []:
        if not isinstance(d, dict) or d.get("node") not in dag.nodes or d.get("node") == node.id:
            errs.append(f"depends_on names an unknown node: {d!r}")
        elif d.get("kind", "uses") not in EDGE_KINDS or d.get("kind") == "variant_of":
            errs.append(f"edge kind {d.get('kind')!r} not allowed")
    own = prop.get("own_definitions") or []
    if not isinstance(own, list) or len(own) > 30:
        errs.append("own_definitions must be a list of at most 30 {name, meaning}")
    else:
        for d in own:
            if not (isinstance(d, dict) and set(d) <= {"name", "meaning"}
                    and re.fullmatch(re.escape(ns) + r"\.[A-Za-z_][A-Za-z0-9_'.]*", str(d.get("name") or ""))
                    and 3 <= len(str(d.get("meaning") or "").strip()) <= 1000):
                errs.append(f"own_definitions entries are {{name: {ns}.<name>, meaning: what it means in the paper}}; "
                            f"got {str(d)[:120]}")
    return errs


def own_definitions(prop: dict) -> list[dict]:
    return [{"name": str(d["name"]), "meaning": " ".join(str(d["meaning"]).split())}
            for d in prop.get("own_definitions") or []]


def _load_raw(node: Node) -> dict:
    return yaml.safe_load(node.path.read_text(encoding="utf-8"))


def _save_raw(node: Node, raw: dict) -> None:
    node.path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")


def _note(raw: dict, text: str) -> None:
    stamp = time.strftime("%Y-%m-%d", time.gmtime())
    raw["notes"] = ((raw.get("notes") or "").rstrip() + f"\n[{stamp}] {text}").strip()[:4000] + "\n"


class _Snapshot:
    """Every file a proposal can touch, so a dry run (feedback) or a rejected proposal restores them exactly."""

    def __init__(self, root: Path, node: Node, lean_file: Path, extra: tuple[Path, ...] = ()):
        self.root = root
        self.extra = {p: (p.read_bytes() if p.exists() else None) for p in extra}
        self.new_dirs = [d for p in extra for d in (p.parent, p.parent.parent) if not d.exists()]
        # Bytes, not text: a text round trip rewrites CRLF checkouts as LF.
        self.files = {node.path: node.path.read_bytes(),
                      root / "lean" / "MBQC.lean": (root / "lean" / "MBQC.lean").read_bytes()}
        self.lean = root / lean_file
        self.lean_before = self.lean.read_bytes() if self.lean.exists() else None
        self.evidence = root / "dag" / "evidence" / node.id
        self.evidence_before = {p: p.read_bytes() for p in self.evidence.rglob("*") if p.is_file()} \
            if self.evidence.exists() else None

    def restore(self) -> None:
        for p, data in self.files.items():
            if p.read_bytes() != data:
                p.write_bytes(data)
        for p, data in self.extra.items():
            if data is None:
                p.unlink(missing_ok=True)
            elif p.read_bytes() != data:
                p.write_bytes(data)
        for d in self.new_dirs:             # folders the proposal created, deepest first, only if left empty
            if d.exists() and not any(d.iterdir()):
                d.rmdir()
        if self.lean_before is None:
            self.lean.unlink(missing_ok=True)
        elif self.lean.read_bytes() != self.lean_before:
            self.lean.write_bytes(self.lean_before)
        shutil.rmtree(self.evidence, ignore_errors=True)
        for p, data in (self.evidence_before or {}).items():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)


def apply_variant(root: Path, dag: Dag, node_id: str, src: Path, prop: dict, run_checks: bool = True,
                  dry_run: bool = False, echo=print) -> dict:
    """A tighten proposal: create the variant node, then check it as a formalization with the implication check
    added. The node file is removed again on a dry run or when the proposal is rejected."""
    row = {"node": node_id, "dry_run": dry_run, "variant_of": prop.get("variant_of")}
    orig = dag.nodes.get(str(prop.get("variant_of")))
    if orig is None or orig.id not in {n.id for n in tighten_targets(dag)}:
        return {**row, "outcome": "rejected", "reason": "variant_of must be a formalized paper theorem (dagtool tighten-targets)"}
    if node_id != next_variant_id(dag, orig):
        return {**row, "outcome": "rejected", "reason": f"the next variant of {orig.id} is {next_variant_id(dag, orig)}"}
    if prop.get("outcome") != "formalized":
        return {**row, "outcome": "rejected", "reason": "a tighten proposal must be a formalization (outcome formalized)"}
    title, statement = str(prop.get("title") or "").strip(), str(prop.get("statement") or "").strip()
    if not title or not statement:
        return {**row, "outcome": "rejected", "reason": "a tighten proposal needs a title and a statement"}
    virtual = Node(id=node_id, kind="theorem", title=title, statement=statement, path=orig.path, raw={"paper": orig.raw["paper"]})
    ns, _ = lean_names(virtual)
    imp = str(prop.get("implies_original") or "")
    if not re.fullmatch(re.escape(ns) + r"\.[A-Za-z_][A-Za-z0-9_']*", imp):
        return {**row, "outcome": "rejected", "reason": f"implies_original must be {ns}.<name>"}
    path = orig.path.parent / f"{node_id}.yaml"
    raw = {"id": node_id, "kind": "theorem", "title": title[:200], "statement": statement[:4000],
           "description": f"A stronger version of {orig.id}, proposed as a tighten proposal.",
           "paper": {**orig.raw["paper"], "theorem_id": node_id},
           "depends_on": [{"node": orig.id, "kind": "variant_of"}], "tags": ["paper", "open", "tighter"]}
    path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
    keep = False
    try:
        out = apply_one(root, node_id, src, run_checks=run_checks, dry_run=dry_run, echo=echo,
                        extra_fixed=[{"test": "equivalence/implies_original", "name": "implies-original",
                                      "params": {"original": orig.lean_decl, "proof": imp}}])
        keep = bool(out.get("accepted")) and out.get("outcome") == "formalized" and not dry_run
        return {**out, "variant_of": orig.id, "title": title, "statement": statement}
    finally:
        if not keep:
            path.unlink(missing_ok=True)


# ---------------------------------------------------------------- theorem families

def part_id(parent: str, suffix: str) -> str:
    return f"{parent}__{suffix}"


def is_part(node: Node) -> bool:
    return "part" in node.tags or bool((node.raw.get("paper") or {}).get("part_of"))


def family_parts(dag: Dag, node_id: str) -> list[str]:
    return [e.src for e in dag.edges if e.dst == node_id and e.kind == "part_of"]


NONRESULT_TAGS = ("not-formalizable", "unproved")


def splittable(node: Node) -> bool:
    """A bundled paper theorem that can still be split: no Lean yet, no checks, not a family, not itself a part,
    and either open or closed with an honest non-result (one of its claims could not be stated or proved, which is
    exactly when splitting helps)."""
    return (isinstance(node.raw.get("paper"), dict) and not node.lean_decl and not node.checks
            and not set(node.tags) & {"family", "split-rejected", "formalized", "counterexample-suspected"}
            and not is_part(node))


def split_targets(dag: Dag, only: set[str] | None = None) -> list[Node]:
    """Paper theorems the splitter may look at: the open ones and those closed as not formalizable or unproved."""
    return sorted((n for n in dag.nodes.values() if (not only or n.id in only) and splittable(n)), key=lambda n: n.id)


def validate_split(dag: Dag, node: Node, prop: dict) -> list[str]:
    """Structural checks only: what the parts say is reviewed by a person, like any formalized statement."""
    errs = []
    if prop.get("node") not in (None, node.id):
        errs.append(f"proposal.json names node {prop.get('node')!r}, not {node.id}")
    parts = prop.get("parts")
    if not isinstance(parts, list) or not 2 <= len(parts) <= MAX_PARTS:
        return errs + [f"a split has 2 to {MAX_PARTS} parts (use outcome no_split for a single claim)"]
    suffixes = []
    for i, part in enumerate(parts):
        if not isinstance(part, dict):
            errs.append(f"part {i} is not an object")
            continue
        suf = str(part.get("suffix") or "")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", suf):
            errs.append(f"part {i}: suffix must be lowercase letters, digits and _ (got {suf!r})")
        if part_id(node.id, suf) in dag.nodes:
            errs.append(f"part {i}: {part_id(node.id, suf)} already exists")
        suffixes.append(suf)
        title, statement = str(part.get("title") or "").strip(), str(part.get("statement") or "").strip()
        if not 3 <= len(title) <= 200:
            errs.append(f"part {suf}: title of 3 to 200 characters")
        if not 20 <= len(statement) <= 4000:
            errs.append(f"part {suf}: a self-contained statement of 20 to 4000 characters")
        if " ".join(statement.split()) == " ".join(node.statement.split()):
            errs.append(f"part {suf}: repeats the whole theorem; a part states one claim")
        if part.get("kind") not in PART_KINDS:
            errs.append(f"part {suf}: kind must be one of {', '.join(PART_KINDS)}")
    if len(set(suffixes)) != len(suffixes):
        errs.append("part suffixes must be distinct")
    known = set(suffixes)
    deps = {str(p.get("suffix")): [str(d) for d in (p.get("depends_on") or [])] for p in parts if isinstance(p, dict)}
    for suf, ds in deps.items():
        for d in ds:
            if d not in known or d == suf:
                errs.append(f"part {suf}: depends_on names {d!r}, not another part")
    seen, stack = set(), set()

    def cyclic(u):
        if u in stack:
            return True
        if u in seen:
            return False
        seen.add(u)
        stack.add(u)
        bad = any(cyclic(v) for v in deps.get(u, []) if v in known)
        stack.discard(u)
        return bad
    if any(cyclic(u) for u in deps):
        errs.append("the parts' depends_on edges form a cycle")
    cov = prop.get("coverage")
    if not isinstance(cov, list) or not cov:
        errs.append("coverage maps every claim of the theorem to the part that carries it: [{claim, part}]")
    else:
        for c in cov:
            if not (isinstance(c, dict) and str(c.get("claim") or "").strip() and c.get("part") in known):
                errs.append(f"coverage entries are {{claim, part}} with part one of the suffixes; got {str(c)[:120]}")
                break
        else:
            missing = known - {c["part"] for c in cov}
            if missing:
                errs.append("every part must carry at least one claim of the theorem: " + ", ".join(sorted(missing)))
    return errs


def apply_split(root: Path, dag: Dag, node: Node, src: Path, prop: dict, dry_run: bool = False, echo=print) -> dict:
    """split: the parts become theorem nodes beside the parent, which becomes a family (part_of edges, tag "family",
    no longer an open theorem). no_split: nothing changes. unsplit: a person rejected the split; the parts are removed
    and the parent is open again (refused once a part has Lean). Rejected proposals change nothing."""
    row = {"node": node.id, "dry_run": dry_run}
    outcome, reason = prop["outcome"], str(prop.get("reason") or "")[:600]
    if outcome == "no_split":
        return {**row, "outcome": "no_split", "reason": reason, "accepted": True}
    attempts = src / "attempts.json"
    raw_before = node.path.read_text(encoding="utf-8")
    written: list[Path] = []
    removed: dict[Path, str] = {}

    def restore():
        node.path.write_text(raw_before, encoding="utf-8")
        for f in written:
            f.unlink(missing_ok=True)
        for f, text in removed.items():
            f.write_text(text, encoding="utf-8")

    def keep_record() -> None:
        if attempts.exists():
            dest = root / "dag" / "proposals" / node.id
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(attempts, dest / time.strftime("attempts-%Y%m%dT%H%M%SZ.json", time.gmtime()))

    raw = _load_raw(node)
    if outcome == "unsplit":
        if "family" not in node.tags:
            return {**row, "outcome": "rejected", "reason": "not a theorem family: nothing to unsplit"}
        parts = [dag.nodes[i] for i in family_parts(dag, node.id) if i in dag.nodes]
        formal = [p.id for p in parts if p.lean_decl or p.checks]
        if formal:
            return {**row, "outcome": "rejected", "reason": "parts already formalized, remove them by hand: " + ", ".join(formal)}
        users = sorted({e.dst for e in dag.edges if e.src in {p.id for p in parts} and e.dst != node.id
                        and e.dst not in {p.id for p in parts}})
        if users:
            return {**row, "outcome": "rejected", "reason": "other nodes rely on the parts: " + ", ".join(users)}
        for p in parts:
            removed[p.path] = p.path.read_text(encoding="utf-8")
            p.path.unlink()
        raw["depends_on"] = [d for d in raw.get("depends_on") or [] if d.get("kind") != "part_of"] or None
        if raw["depends_on"] is None:
            raw.pop("depends_on")
        raw["tags"] = [t for t in raw.get("tags", []) if t not in ("family", "open")] + ["open", "split-rejected"]
        _note(raw, f"split rejected, {len(parts)} part(s) removed: {reason}")
        _save_raw(node, raw)
        result = {**row, "outcome": "unsplit", "reason": reason, "accepted": True, "removed": [p.id for p in parts]}
    else:
        if not splittable(node):
            return {**row, "outcome": "rejected", "reason": "only an open paper theorem (no Lean, no checks, not a family "
                                                            "or a part) can be split"}
        errs = validate_split(dag, node, prop)
        if errs:
            return {**row, "outcome": "rejected", "reason": "; ".join(errs)}
        ids = []
        for part in prop["parts"]:
            pid = part_id(node.id, part["suffix"])
            ids.append(pid)
            praw = {"id": pid, "kind": "theorem", "title": str(part["title"]).strip()[:200],
                    "statement": str(part["statement"]).strip()[:4000],
                    "description": f"Part of {node.id} ({part['kind']}), split from it by the theorem splitter; the "
                                   "statement awaits human review.",
                    "paper": {**raw["paper"], "theorem_id": pid, "part_of": node.id, "part_kind": part["kind"]},
                    "tags": ["paper", "open", "part", f"part:{part['kind']}"]}
            deps = [{"node": part_id(node.id, d), "kind": "uses"} for d in part.get("depends_on") or []]
            if deps:
                praw["depends_on"] = deps
            f = node.path.parent / f"{pid}.yaml"
            f.write_text(yaml.safe_dump(praw, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
            written.append(f)
        raw["depends_on"] = list(raw.get("depends_on") or []) + [{"node": i, "kind": "part_of"} for i in ids]
        raw["tags"] = [t for t in raw.get("tags", []) if t != "open" and t not in NONRESULT_TAGS] + ["family"]
        cov = "; ".join(f"{c['part']}: {str(c['claim'])[:120]}" for c in prop["coverage"])[:1500]
        _note(raw, f"split into {len(ids)} parts by the theorem splitter ({reason}). Coverage: {cov}")
        _save_raw(node, raw)
        result = {**row, "outcome": "split", "reason": reason, "accepted": True, "parts": ids}
    try:
        load_dag(root)
    except Exception as e:  # noqa: BLE001 - schema or edge problems
        restore()
        return {**row, "outcome": "rejected", "reason": f"the proposal makes the DAG invalid: {e}"}
    if dry_run:
        restore()
    else:
        keep_record()
        echo(f"{node.id}: {result['outcome']} " + ", ".join(result.get("parts") or result.get("removed") or []))
    return result


def describe_split(dag: Dag, node: Node) -> dict:
    """What a split proposal for a bundled theorem looks like (part of the open-theorem brief)."""
    return {
        "splittable": splittable(node), "is_part": is_part(node), "part_of": (node.raw.get("paper") or {}).get("part_of"),
        "part_of_title": dag.nodes[parent].title if (parent := (node.raw.get("paper") or {}).get("part_of")) in dag.nodes else None,
        "part_kind": (node.raw.get("paper") or {}).get("part_kind"),
        "proposal.json": {"node": node.id, "outcome": "split | no_split", "reason": "why (or why it is one claim)",
                          "parts": [{"suffix": "short_name (lowercase)", "title": "short title",
                                     "statement": "one claim, self-contained, with its hypotheses stated",
                                     "kind": " | ".join(PART_KINDS), "depends_on": ["suffix of another part"]}],
                          "coverage": [{"claim": "a claim of the theorem, quoted or paraphrased", "part": "suffix"}]},
        "rules": [f"2 to {MAX_PARTS} parts; one claim each; every claim of the theorem carried by a part",
                  f"each part becomes the node {node.id}__<suffix> and an open theorem of its own",
                  "a theorem with a single claim: outcome no_split (nothing changes)"],
    }


# ---------------------------------------------------------------- references (published results)

REFERENCE_RELATIONS = ("same_result", "better_bound", "weaker_bound", "building_block", "contradicts")
ARXIV_ID_RE = r"\d{4}\.\d{4,5}|[a-z\-]+(\.[A-Z]{2})?/\d{7}"


def fetch_abstract(arxiv_id: str) -> str:
    """The paper's abstract from arXiv's export API (the proposals gate runs with network)."""
    import urllib.parse
    import urllib.request
    import xml.etree.ElementTree as ET
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": arxiv_id})
    req = urllib.request.Request(url, headers={"User-Agent": "dagtool (mbqc-verification)"})
    with urllib.request.urlopen(req, timeout=30) as r:   # noqa: S310 (fixed https endpoint)
        root = ET.fromstring(r.read())
    e = root.find("{http://www.w3.org/2005/Atom}entry")
    return " ".join((e.findtext("{http://www.w3.org/2005/Atom}summary") or "").split()) if e is not None else ""


def norm_text(text: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKC", text or "").replace("-\n", "").replace("{", "").replace("}", "")
    return " ".join(re.sub(r"\$+", "", t).lower().split())


def reference_id(arxiv_id: str) -> str:
    return "ref.arxiv_" + re.sub(r"[^a-z0-9]+", "_", arxiv_id.lower()).strip("_")


def apply_reference(root: Path, dag: Dag, node: Node, prop: dict, dry_run: bool = False, echo=print,
                    abstract=None) -> dict:
    """A published result the literature agent found for a theorem enters the DAG as a reference node: an assumption
    citing the paper, with a sentence quoted from its abstract (checked against arXiv here), linked to the theorem by a
    variant_of edge, which carries no trust. Several theorems citing the same paper share one reference node."""
    abstract = abstract or fetch_abstract
    row = {"node": node.id, "dry_run": dry_run, "kind": "reference"}
    ref = prop.get("reference")
    errs = []
    if prop.get("node") not in (None, node.id):
        errs.append(f"proposal.json names node {prop.get('node')!r}, not {node.id}")
    if not isinstance(ref, dict):
        return {**row, "outcome": "rejected", "reason": "reference must be an object: {arxiv_id, title, year, relation, quote, statement}"}
    aid = re.sub(r"v\d+$", "", str(ref.get("arxiv_id") or "").strip())
    if not re.fullmatch(ARXIV_ID_RE, aid):
        errs.append("reference.arxiv_id must be an arXiv id")
    if ref.get("relation") not in REFERENCE_RELATIONS:
        errs.append("reference.relation must be one of " + ", ".join(REFERENCE_RELATIONS))
    if not 20 <= len(str(ref.get("statement") or "").strip()) <= 2000:
        errs.append("reference.statement: the published result in words (20 to 2000 characters)")
    if not 20 <= len(str(ref.get("quote") or "").strip()) <= 600:
        errs.append("reference.quote: a sentence from its abstract (20 to 600 characters)")
    if not 3 <= len(str(ref.get("title") or "").strip()) <= 400:
        errs.append("reference.title is required")
    if not errs:
        try:
            text = abstract(aid)
        except Exception as e:  # noqa: BLE001 - network
            return {**row, "outcome": "rejected", "reason": f"could not reach arXiv to check the quote: {e}"}
        if not text:
            errs.append(f"arXiv has no abstract for {aid}")
        elif norm_text(ref["quote"]) not in norm_text(text):
            errs.append("the quote is not in the paper's arXiv abstract")
    if errs:
        return {**row, "outcome": "rejected", "reason": "; ".join(errs)}
    rid = reference_id(aid)
    path = root / "dag" / "nodes" / "references" / f"{rid}.yaml"
    before = path.read_text(encoding="utf-8") if path.exists() else None
    if rid in dag.nodes:
        raw = _load_raw(dag.nodes[rid])
        path = dag.nodes[rid].path
        before = path.read_text(encoding="utf-8")
        if any(d.get("node") == node.id for d in raw.get("depends_on") or []):
            return {**row, "outcome": "rejected", "reason": f"{rid} already cites this theorem"}
        raw["depends_on"] = list(raw.get("depends_on") or []) + [{"node": node.id, "kind": "variant_of"}]
        if ref["relation"] not in raw.get("tags", []):
            raw["tags"] = list(raw.get("tags", [])) + [ref["relation"]]
    else:
        year = int(ref.get("year") or 0)
        raw = {"id": rid, "kind": "assumption",
               "title": f"Published: {str(ref['title']).strip()[:160]}" + (f" ({year})" if year else ""),
               "statement": f"{str(ref['statement']).strip()}\n\nFrom the abstract: “{str(ref['quote']).strip()}”",
               "description": "A published result the literature agent found and quoted; the quote was checked against "
                              "arXiv. A reference, not a verified result: it is linked to the theorems it bears on by "
                              "variant_of edges, which carry no trust.",
               "source": {"citation": f"{str(ref['title']).strip()}" + (f" ({year})" if year else "") + f", arXiv:{aid}",
                          "url": f"https://arxiv.org/abs/{aid}", "exact_form": str(ref["quote"]).strip()},
               "depends_on": [{"node": node.id, "kind": "variant_of"}],
               "tags": ["reference", "literature", ref["relation"]]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
    try:
        load_dag(root)
    except Exception as e:  # noqa: BLE001
        if before is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(before, encoding="utf-8")
        return {**row, "outcome": "rejected", "reason": f"the reference makes the DAG invalid: {e}"}
    if dry_run:
        if before is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(before, encoding="utf-8")
    else:
        echo(f"{node.id}: reference {rid} ({ref['relation']})")
    return {**row, "outcome": "reference_added", "accepted": True, "target": rid, "reason": str(prop.get("reason") or "")[:600],
            "checks": []}


# ---------------------------------------------------------------- bound records

BOUND_OUTCOMES = ("bound", "improve")
BOUND_MAX_POINTS = 100_000
NAME_RE = r"[A-Za-z_][A-Za-z0-9_]*"


def has_bound(node: Node) -> bool:
    return isinstance(node.raw.get("bound"), dict)


def bound_targets(dag: Dag, only: set[str] | None = None) -> list[Node]:
    """Paper theorems and parts that can get a bound record: no Lean, no checks, not a family, open or closed as a
    non-result (a quantitative claim can be checked even when its theorem could not be formalized)."""
    return sorted((n for n in dag.nodes.values()
                   if (not only or n.id in only) and isinstance(n.raw.get("paper"), dict) and not n.lean_decl
                   and not n.checks and not has_bound(n)
                   and not set(n.tags) & {"family", "formalized", "counterexample-suspected"}),
                  key=lambda n: n.id)


def better_variants(dag: Dag, node_id: str) -> list[str]:
    return [e.dst for e in dag.edges if e.src == node_id and e.kind == "variant_of"
            and e.dst in dag.nodes and has_bound(dag.nodes[e.dst])]


def improve_targets(dag: Dag, only: set[str] | None = None) -> list[Node]:
    """Bound records that hold (bound/holds passed) and are the latest of their chain: nothing improves them yet."""
    from .status import compute
    st = compute(dag)
    return sorted((n for n in dag.nodes.values()
                   if (not only or n.id in only) and has_bound(n) and not better_variants(dag, n.id)
                   and st[n.id].eff_truth in ("bounded", "proved", "proved_modulo")),
                  key=lambda n: n.id)


def chain(dag: Dag, node: Node) -> list[dict]:
    """The improvements leading to `node`, oldest first: each with its bound expression and recorded gain."""
    out, cur = [], node
    while cur is not None and has_bound(cur):
        out.append({"node": cur.id, "expression": cur.raw["bound"].get("expression"), "gain": cur.raw["bound"].get("gain")})
        prev = next((e.src for e in dag.edges if e.dst == cur.id and e.kind == "variant_of"), None)
        cur = dag.nodes.get(prev) if prev else None
    return out[::-1]


def validate_bound(rec, checks_py: str | None, root: Path) -> list[str]:
    """A bound record's form; the numbers are judged by its checks."""
    from .suites import functions, load_policy, scan_python
    from checks.finite.exhaustive import axis
    errs = []
    if not isinstance(rec, dict):
        return ["bound must be an object: {quantity, direction, expression, domain, ...}"]
    if not 3 <= len(str(rec.get("quantity") or "").strip()) <= 200:
        errs.append("bound.quantity: what is bounded, in words (3 to 200 characters)")
    if rec.get("direction") not in ("upper", "lower"):
        errs.append("bound.direction must be upper or lower")
    if not 1 <= len(str(rec.get("expression") or "").strip()) <= 500:
        errs.append("bound.expression: the bound as a formula, as the paper writes it (or as improved)")
    for k in ("source", "construction", "unit"):
        if len(str(rec.get(k) or "")) > 2000:
            errs.append(f"bound.{k} is too long")
    dom = rec.get("domain")
    if not isinstance(dom, dict) or not dom:
        errs.append("bound.domain: {VAR: {range: [LOW, HIGH]} | {values: [...]}}, the finite domain it is checked on")
    else:
        try:
            size = 1
            for k, v in dom.items():
                size *= len(axis(k, v))
            if size > BOUND_MAX_POINTS:
                errs.append(f"bound.domain has {size} points, more than {BOUND_MAX_POINTS}")
            if size < 2:
                errs.append("bound.domain needs at least 2 points")
        except (ValueError, TypeError) as e:
            errs.append(f"bound.domain: {e}")
    names = {k: str(rec.get(k) or default) for k, default in (("quantity_fn", "quantity"), ("bound_fn", "bound"))}
    for k, v in names.items():
        if not re.fullmatch(NAME_RE, v):
            errs.append(f"bound.{k} must be a Python function name")
    if checks_py is None:
        errs.append("checks.py is required: the functions computing the quantity and the bound")
    else:
        problems = scan_python(checks_py, load_policy(root)["predicate_imports"])
        if problems:
            errs.append("checks.py refused: " + "; ".join(problems))
        else:
            missing = [v for v in names.values() if v not in functions(checks_py)]
            if missing:
                errs.append("checks.py must define " + ", ".join(missing))
    return errs


def apply_bound(root: Path, dag: Dag, node: Node, src: Path, prop: dict, run_checks: bool = True,
                dry_run: bool = False, echo=print) -> dict:
    """bound: record the theorem's own bound on its node, checked by bound/holds. improve: a variant node with a
    better bound (and possibly a better construction), checked by bound/holds and bound/improves against the bound it
    improves. Rejected proposals change nothing."""
    outcome = prop["outcome"]
    row = {"node": node.id, "dry_run": dry_run, "kind": outcome}
    rec = prop.get("bound")
    checks_py = (src / "checks.py").read_text(encoding="utf-8") if (src / "checks.py").exists() else None
    if prop.get("node") not in (None, node.id):
        return {**row, "outcome": "rejected", "reason": f"proposal.json names node {prop.get('node')!r}, not {node.id}"}
    errs = validate_bound(rec, checks_py, root)
    if outcome == "bound" and node.id not in {n.id for n in bound_targets(dag)}:
        errs.insert(0, "not a theorem that can get a bound record (dagtool bound-targets)")
    if outcome == "improve":
        if node.id not in {n.id for n in improve_targets(dag)}:
            errs.insert(0, "not the latest bound record of its chain, or its bound does not hold yet (dagtool improve-targets)")
        elif isinstance(rec, dict):
            old = node.raw["bound"]
            if rec.get("direction") != old.get("direction"):
                errs.append("an improvement keeps the direction of the bound it improves")
            if " ".join(str(rec.get("quantity", "")).split()).lower() != " ".join(str(old.get("quantity", "")).split()).lower():
                errs.append(f"an improvement bounds the same quantity: {old.get('quantity')!r}")
            if rec.get("domain") != old.get("domain"):
                errs.append("an improvement is checked on the same domain as the bound it improves")
        if not 20 <= len(str(prop.get("statement") or "").strip()) <= 4000:
            errs.append("statement: the improved claim in words (20 to 4000 characters)")
    if errs:
        return {**row, "outcome": "rejected", "reason": "; ".join(errs)}
    rec = {k: rec[k] for k in ("quantity", "unit", "direction", "expression", "domain", "source", "construction",
                               "quantity_fn", "bound_fn") if k in rec}
    rec.setdefault("quantity_fn", "quantity")
    rec.setdefault("bound_fn", "bound")
    reason = str(prop.get("reason") or "")[:600]

    if outcome == "bound":
        target_id, raw, path = node.id, _load_raw(node), node.path
    else:
        root_id = node.raw["bound"].get("root") or node.id
        k = 1 + sum(1 for i in dag.nodes if i.startswith(root_id + "_better"))
        target_id = f"{root_id}_better{k}"
        path = node.path.parent / f"{target_id}.yaml"
        raw = {"id": target_id, "kind": node.kind if node.kind in ("theorem", "lemma") else "theorem",
               "title": str(prop.get("title") or f"{node.title}: improved bound {k}")[:200],
               "statement": str(prop["statement"]).strip()[:4000],
               "description": f"An improved bound for {node.id}, proposed by an agent; checked by bound/holds and "
                              "bound/improves; the statement awaits human review.",
               "depends_on": [{"node": node.id, "kind": "variant_of"}], "tags": ["bound-record", "improved-bound"]}
        if isinstance(node.raw.get("paper"), dict):
            raw["paper"] = {**node.raw["paper"], "theorem_id": target_id}
            raw["tags"].insert(0, "paper")
        rec["root"] = root_id
        rec["improves"] = node.id
    pred = root / "dag" / "predicates" / f"{target_id}.py"
    evidence = root / "dag" / "evidence" / target_id
    saved = {f: (f.read_bytes() if f.exists() else None) for f in (path, pred)}
    evidence_before = {f: f.read_bytes() for f in evidence.rglob("*") if f.is_file()} if evidence.exists() else None
    attempts = src / "attempts.json"

    def restore():
        for f, data in saved.items():
            if data is None:
                f.unlink(missing_ok=True)
            elif f.read_bytes() != data:
                f.write_bytes(data)
        shutil.rmtree(evidence, ignore_errors=True)
        for f, data in (evidence_before or {}).items():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

    def reject(why: str, **extra) -> dict:
        restore()
        return {**row, "outcome": "rejected", "reason": why, **extra}

    pred.parent.mkdir(parents=True, exist_ok=True)
    pred.write_text(checks_py, encoding="utf-8")
    rel = pred.relative_to(root).as_posix()
    params = {"functions": rel, "quantity": rec["quantity_fn"], "bound": rec["bound_fn"],
              "direction": rec["direction"], "domain": rec["domain"]}
    checks = [{"test": "bound/holds", "name": "bound_holds", "params": params, "origin": "verifier"}]
    code = {rel}
    if outcome == "improve":
        old_file = f"dag/predicates/{node.id}.py"
        checks.append({"test": "bound/improves", "name": "bound_improves", "origin": "verifier",
                       "params": {"functions": rel, "bound": rec["bound_fn"],
                                  "original": f"{old_file}:{node.raw['bound'].get('bound_fn', 'bound')}",
                                  "direction": rec["direction"], "domain": rec["domain"]}})
        code.add(old_file)
    raw["bound"] = rec
    raw["checks"] = list(raw.get("checks") or []) + checks
    raw["code"] = sorted(set(raw.get("code") or []) | code)
    if outcome == "bound":
        raw["tags"] = [t for t in raw.get("tags", []) if t not in ("open",) + NONRESULT_TAGS] + ["bound-record"]
        _note(raw, f"bound record: {rec['quantity']} {'<=' if rec['direction'] == 'upper' else '>='} "
                   f"{rec['expression']}; {reason}")

    def save():
        path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")

    save()
    try:
        dag = load_dag(root)
    except Exception as e:  # noqa: BLE001 - schema or edge problems
        return reject(f"the proposal makes the DAG invalid: {e}")
    done = "bound_recorded" if outcome == "bound" else "improved"
    result = {**row, "outcome": done, "reason": reason, "accepted": True, "target": target_id, "checks": [],
              "bound": raw["bound"], **({"variant_of": node.id, "title": raw["title"], "statement": raw["statement"]}
                                        if outcome == "improve" else {})}
    if run_checks:
        from .runner import plan, run
        from .status import compute
        from .verdict_report import compact
        records = run(dag, plan(dag, node_ids={target_id}), echo=lambda *a, **k: None)
        result["checks"] = [{"name": r["name"], "test": r["test"], "kind": r["kind"], "outcome": r["result"]["outcome"],
                             "grants": r["result"]["grants"], "summary": r["result"]["summary"], "origin": "verifier",
                             **({"payload": compact(r["result"]["evidence"])} if compact(r["result"]["evidence"]) else {})}
                            for r in records]
        bad = [c for c in result["checks"] if c["outcome"] in ("fail", "error")]
        if bad:
            return reject("checks did not pass: " + "; ".join(f"{c['name']}: {c['summary']}" for c in bad),
                          checks=result["checks"])
        gate = [f for f in compute(load_dag(root))[target_id].flags
                if f.code in ("check_failed", "missing_evidence")]
        if gate:
            return reject("the result would fail the CI gate: " + "; ".join(f"{f.code}: {f.message}" for f in gate),
                          checks=result["checks"])
        ev = {r["test"]: r["result"]["evidence"] for r in records}
        if ev.get("bound/holds", {}).get("relative_gap") is not None:
            result["relative_gap"] = ev["bound/holds"]["relative_gap"]
        if ev.get("bound/improves", {}).get("gain") is not None:
            # The gain is not an input of any check (hashing.input_hash), so recording it leaves the evidence fresh.
            result["gain"] = raw["bound"]["gain"] = ev["bound/improves"]["gain"]
            save()
    if dry_run:
        restore()
    else:
        if attempts.exists():
            dest = root / "dag" / "proposals" / target_id
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(attempts, dest / time.strftime("attempts-%Y%m%dT%H%M%SZ.json", time.gmtime()))
        echo(f"{node.id}: {done} -> {target_id}" + (f" (gain {result['gain']:.1%})" if result.get("gain") else ""))
    return result


def describe_bound(dag: Dag, node: Node) -> dict:
    """What a bound record or an improvement looks like (part of the brief)."""
    improving = has_bound(node)
    rec_format = {"quantity": "what is bounded, in words (e.g. measured non-data ports of the streamed pattern)",
                  "unit": "optional", "direction": "upper | lower", "expression": "the bound as a formula",
                  "domain": {"VAR": {"range": ["LOW", "HIGH"]}}, "source": "where it comes from (paper equation, or how it was improved)",
                  "construction": "the construction whose quantity checks.py computes",
                  "quantity_fn": "quantity", "bound_fn": "bound"}
    out = {"proposal.json": {"node": node.id, "outcome": "improve" if improving else "bound", "reason": "one line",
                             "bound": rec_format,
                             **({"statement": "the improved claim in words", "title": "optional"} if improving else {})},
           "checks.py": "def quantity(**point) -> number: what the construction achieves (build it and count, or "
                        "compute it); def bound(**point) -> number: the bound. Only the policy's imports "
                        "(math, fractions, itertools, functools, mbqc_verify); no I/O.",
           "checks": ["bound/holds: the verifier compares quantity with bound at every domain point (it writes the "
                      "comparison, not you)"] + (["bound/improves: your bound is never worse than the current one on its "
                                                   "domain and strictly better somewhere; gain = 1 - sum(new)/sum(old) for an "
                                                   "upper bound"] if improving else []),
           "rules": [f"the domain has at most {BOUND_MAX_POINTS} points"]
                    + (["the same quantity, direction and domain as the current bound"] if improving else
                       ["the bound the theorem states, faithfully: the paper's quantity, direction and formula"])}
    if improving:
        pred = dag.root / "dag" / "predicates" / f"{node.id}.py"
        out.update(current=node.raw["bound"], current_functions=pred.read_text(encoding="utf-8") if pred.exists() else None,
                   chain=chain(dag, node))
    return out


def apply_one(root: Path, node_id: str, src: Path, run_checks: bool = True, dry_run: bool = False,
              echo=print, extra_fixed: list[dict] | None = None) -> dict:
    """Check one proposal and, unless dry_run, add it to the DAG. Rejected proposals change nothing."""
    dag = load_dag(root)
    node = dag.nodes.get(node_id)
    row = {"node": node_id, "dry_run": dry_run}
    try:
        peek = json.loads((src / "proposal.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        peek = None
    if node is None and isinstance(peek, dict) and peek.get("variant_of"):
        return apply_variant(root, dag, node_id, src, peek, run_checks=run_checks, dry_run=dry_run, echo=echo)
    if node is not None and isinstance(peek, dict) and peek.get("outcome") == PROOF_OUTCOME:
        return apply_proof(root, dag, node, src, peek, run_checks=run_checks, dry_run=dry_run, echo=echo)
    if node is not None and isinstance(peek, dict) and peek.get("outcome") in SPLIT_OUTCOMES:
        return apply_split(root, dag, node, src, peek, dry_run=dry_run, echo=echo)
    if node is not None and isinstance(peek, dict) and peek.get("outcome") == "reference":
        return apply_reference(root, dag, node, peek, dry_run=dry_run, echo=echo)
    if node is not None and isinstance(peek, dict) and peek.get("outcome") in BOUND_OUTCOMES:
        return apply_bound(root, dag, node, src, peek, run_checks=run_checks, dry_run=dry_run, echo=echo)
    if node is None or node_id not in {n.id for n in open_theorems(dag)}:
        return {**row, "outcome": "skipped", "reason": "not an open paper theorem"}
    ns, lean_file = lean_names(node)
    if not (src / "proposal.json").exists():
        return {**row, "outcome": "rejected", "reason": "no proposal.json"}
    try:
        prop = json.loads((src / "proposal.json").read_text(encoding="utf-8"))
        assert isinstance(prop, dict)
    except (ValueError, AssertionError):
        return {**row, "outcome": "rejected", "reason": "proposal.json is not a JSON object"}
    errs = validate_proposal(dag, node, prop, ns)
    if errs:
        return {**row, "outcome": "rejected", "reason": "; ".join(errs)}
    reason = str(prop.get("reason") or "")[:600]
    snap = _Snapshot(root, node, lean_file)
    attempts = src / "attempts.json"

    def keep_record() -> None:
        if attempts.exists() and not dry_run:
            dest = root / "dag" / "proposals" / node_id
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(attempts, dest / time.strftime("attempts-%Y%m%dT%H%M%SZ.json", time.gmtime()))

    outcome = prop["outcome"]
    if outcome != "formalized":
        tag = {"unproved": "unproved", "not_formalizable": "not-formalizable", "counterexample": "counterexample-suspected"}[outcome]
        if dry_run:
            return {**row, "outcome": tag, "reason": reason, "accepted": True}
        raw = _load_raw(node)
        raw["tags"] = [t for t in raw.get("tags", []) if t not in DONE_TAGS] + [tag]
        _note(raw, f"proposal recorded as {tag}: {reason}" + (f" Notes: {prop['notes']}" if prop.get("notes") else ""))
        _save_raw(node, raw)
        keep_record()
        return {**row, "outcome": tag, "reason": reason, "accepted": True}
    if not (src / "theorem.lean").exists():
        return {**row, "outcome": "rejected", "reason": "outcome formalized but no theorem.lean"}
    text = (src / "theorem.lean").read_text(encoding="utf-8")
    problems = scan_lean(text)
    if problems or f"namespace {ns}" not in text:
        return {**row, "outcome": "rejected", "reason": "Lean file rejected: " + "; ".join(problems or [f"not inside namespace {ns}"])}
    from .suites import validate_suite
    if not (src / "suite.json").exists():
        return {**row, "outcome": "rejected", "reason": "suite.json is required with a formalization: the claim type "
                                                          "and the checks proposed beyond the fixed Lean ones"}
    try:
        suite = json.loads((src / "suite.json").read_text(encoding="utf-8"))
    except ValueError:
        return {**row, "outcome": "rejected", "reason": "suite.json is not JSON"}
    checks_py = (src / "checks.py").read_text(encoding="utf-8") if (src / "checks.py").exists() else None
    suite_errs, suite_checks = validate_suite(root, node_id, ns, suite, checks_py)
    if suite_errs:
        return {**row, "outcome": "rejected", "reason": "suite rejected: " + "; ".join(suite_errs), "suite_errors": suite_errs}
    pred_file = root / "dag" / "predicates" / f"{node_id}.py"
    snap = _Snapshot(root, node, lean_file, extra=(pred_file,))

    # apply: the Lean file, the import, the node's fixed checks and the proposed edges (never its statement)
    target = root / lean_file
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _set_import(root, lean_file, True)
    if checks_py is not None:
        pred_file.parent.mkdir(parents=True, exist_ok=True)
        pred_file.write_text(checks_py, encoding="utf-8")

    def reject(why: str, **extra) -> dict:
        snap.restore()
        return {**row, "outcome": "rejected", "reason": why, **extra}

    if run_checks:
        try:
            ok, compiled = lean_check(root, lean_file.as_posix())
        except Exception as e:  # noqa: BLE001 - no toolchain, or it could not start
            return reject(f"the Lean toolchain could not run: {e}")
        if not ok:
            return reject("the Lean file does not compile", compiler=compiled)
    raw = _load_raw(node)
    raw["lean_decl"] = prop["lean_decl"]
    if own_definitions(prop):
        raw["own_definitions"] = own_definitions(prop)
    else:
        raw.pop("own_definitions", None)
    deps = [{k: v for k, v in {"node": d["node"], "kind": d.get("kind", "uses"), "note": d.get("note")}.items() if v}
            for d in prop.get("depends_on") or []]
    if deps:
        raw["depends_on"] = deps
    fixed = [{"test": "lean/proof"}, {"test": "vocabulary/vetted_constants", "params": {"own_definitions": True}},
             {"test": "nonvacuity/witness", "params": {"witness": prop["witness"]}} if prop.get("witness")
             else {"test": "nonvacuity/witness"}]
    raw["checks"] = [{**c, "origin": "verifier"} for c in fixed + list(extra_fixed or [])] + suite_checks
    if checks_py is not None:
        raw["code"] = sorted(set(raw.get("code") or []) | {pred_file.relative_to(root).as_posix()})
    raw["tags"] = [t for t in raw.get("tags", []) if not t.startswith("claim:")] + [f"claim:{suite['claim_type']}"]
    if prop.get("statement_tex"):
        raw["statement_tex"] = str(prop["statement_tex"])[:4000]
    raw["tags"] = [t for t in raw.get("tags", []) if t not in ("open",) + DONE_TAGS] + ["formalized"]
    _note(raw, "formalized from a submitted proposal; the statement awaits human review. "
          + (f"It uses {len(raw['own_definitions'])} definition(s) of its own, not yet vetted, so its faithfulness is "
             "not tested. " if raw.get("own_definitions") else "") + str(prop.get("notes") or ""))
    _save_raw(node, raw)
    try:
        dag = load_dag(root)
    except Exception as e:  # noqa: BLE001 - schema or edge problems
        return reject(f"the proposal makes the DAG invalid: {e}")
    if not run_checks:
        if dry_run:
            snap.restore()
        else:
            keep_record()
        return {**row, "outcome": "formalized", "reason": reason, "accepted": True, "checks": []}
    from .runner import plan, run
    records = run(dag, plan(dag, node_ids={node_id}), echo=lambda *a, **k: None)
    from .verdict_report import compact
    checks = [{"name": r["name"], "test": r["test"], "kind": r["kind"], "outcome": r["result"]["outcome"], "grants": r["result"]["grants"],
               "summary": r["result"]["summary"], "origin": _origin(raw, r["name"]),
               **({"payload": compact(r["result"]["evidence"])} if compact(r["result"]["evidence"]) else {})}
              for r in records]
    bad = [c for c in checks if c["outcome"] in ("fail", "error")]
    if bad:
        return reject("checks did not pass: " + "; ".join(f"{c['name']}: {c['summary']}" for c in bad), checks=checks)
    from .status import compute
    gate = [f for f in compute(load_dag(root))[node_id].flags
            if f.code in ("check_failed", "mutation_survived", "missing_evidence")
            or (f.code == "convention_mismatch" and f.level == "warn")]
    if gate:   # would fail `dagtool check` in verify
        return reject("the result would fail the CI gate: " + "; ".join(f"{f.code}: {f.message}" for f in gate), checks=checks)
    if dry_run:
        snap.restore()
    else:
        keep_record()
        echo(f"{node_id}: formalized; " + ", ".join(f"{c['name']} {c['outcome']}" for c in checks))
    return {**row, "outcome": "formalized", "reason": reason, "accepted": True, "checks": checks}


def _origin(raw: dict, name: str) -> str:
    """Who asked for a check: the verifier (fixed) or the proposal's suite."""
    for c in raw.get("checks") or []:
        if (c.get("name") or str(c.get("test", "")).split("/")[0]) == name:
            return c.get("origin", "verifier")
    return "verifier"


def apply_proof(root: Path, dag: Dag, node: Node, src: Path, prop: dict, run_checks: bool = True,
                dry_run: bool = False, echo=print) -> dict:
    """Another Lean proof of a formalized theorem: its own file, the lean_proof check, nothing else changes."""
    row = {"node": node.id, "dry_run": dry_run, "kind": "proof"}
    if node.id not in {n.id for n in proof_targets(dag)}:
        return {**row, "outcome": "skipped", "reason": "not a formalized paper theorem (formalize it first)"}
    proofs = proofs_of(node)
    k = len(proofs) + 1
    ns, lean_file = proof_names(node, k)
    errs = []
    if prop.get("node") not in (None, node.id):
        errs.append(f"proposal.json names node {prop.get('node')!r}, not {node.id}")
    if prop.get("extra_checks") or prop.get("depends_on"):
        errs.append("a proof proposal cannot choose checks or edges: it only adds a proof")
    if not re.fullmatch(re.escape(ns) + r"\.[A-Za-z_][A-Za-z0-9_']*", prop.get("lean_decl") or ""):
        errs.append(f"lean_decl must be {ns}.<name> (this is proof {k})")
    approach = " ".join(str(prop.get("approach") or "").split())
    if not approach:
        errs.append("approach: say in one line which idea this proof uses")
    if not (src / "theorem.lean").exists():
        errs.append("no theorem.lean")
    if errs:
        return {**row, "outcome": "rejected", "reason": "; ".join(errs)}
    text = (src / "theorem.lean").read_text(encoding="utf-8")
    problems = scan_lean(text)
    if problems or f"namespace {ns}" not in text:
        return {**row, "outcome": "rejected", "reason": "Lean file rejected: " + "; ".join(problems or [f"not inside namespace {ns}"])}
    earlier = [root / lean_names(node)[1]] + [root / proof_names(node, p["index"])[1] for p in proofs[1:]]
    if any(f.exists() and _normalized(f.read_text(encoding="utf-8")) == _normalized(text) for f in earlier):
        return {**row, "outcome": "rejected", "reason": "the file repeats an earlier proof"}

    snap = _Snapshot(root, node, lean_file)
    target = root / lean_file
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    _set_import(root, lean_file, True)

    def reject(why: str, **extra) -> dict:
        snap.restore()
        return {**row, "outcome": "rejected", "reason": why, **extra}

    if run_checks:
        try:
            ok, compiled = lean_check(root, lean_file.as_posix())
        except Exception as e:  # noqa: BLE001 - no toolchain, or it could not start
            return reject(f"the Lean toolchain could not run: {e}")
        if not ok:
            return reject("the Lean file does not compile", compiler=compiled)
    raw = _load_raw(node)
    name = f"lean-proof-{k}"
    raw["checks"] = list(raw.get("checks") or []) + [{"test": "lean_proof/independent_proof", "name": name, "params": {
        "decl": prop["lean_decl"], "approach": approach[:300], "added": time.strftime("%Y-%m-%d", time.gmtime())}}]
    _note(raw, f"proof {k} added from a submitted proposal ({approach[:200]}). " + str(prop.get("notes") or ""))
    _save_raw(node, raw)
    try:
        dag = load_dag(root)
    except Exception as e:  # noqa: BLE001
        return reject(f"the proposal makes the DAG invalid: {e}")
    checks = []
    if run_checks:
        from .runner import plan, run
        records = [r for r in run(dag, plan(dag, node_ids={node.id}), echo=lambda *a, **k: None)]
        checks = [{"name": r["name"], "test": r["test"], "kind": r["kind"], "outcome": r["result"]["outcome"],
                   "grants": r["result"]["grants"], "summary": r["result"]["summary"]} for r in records]
        bad = [c for c in checks if c["outcome"] in ("fail", "error")]
        if bad:
            return reject("checks did not pass: " + "; ".join(f"{c['name']}: {c['summary']}" for c in bad), checks=checks)
        if not any(c["name"] == name and c["outcome"] == "pass" for c in checks):
            return reject(f"{name} did not run", checks=checks)
    if dry_run:
        snap.restore()
    else:
        attempts = src / "attempts.json"
        if attempts.exists():
            dest = root / "dag" / "proposals" / node.id
            dest.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(attempts, dest / time.strftime("attempts-%Y%m%dT%H%M%SZ.json", time.gmtime()))
        echo(f"{node.id}: proof {k} added; " + ", ".join(f"{c['name']} {c['outcome']}" for c in checks))
    return {**row, "outcome": "proof_added", "index": k, "reason": approach, "accepted": True, "checks": checks}


def apply(root: Path, in_dir: Path, run_checks: bool = True, echo=print) -> list[dict]:
    rows = []
    for src in sorted(p for p in in_dir.iterdir() if p.is_dir()):
        row = apply_one(root, src.name, src, run_checks=run_checks, echo=echo)
        echo(f"{row['node']}: {row['outcome']}{' — ' + row['reason'] if row.get('reason') else ''}")
        rows.append(row)
    return rows


def feedback(root: Path, src: Path, run_checks: bool = True) -> dict:
    """Exactly what apply-proposals would do, then restore every file: the verifier's verdict on a proposal."""
    node_id = src.name
    try:
        node_id = json.loads((src / "proposal.json").read_text(encoding="utf-8")).get("node") or node_id
    except (OSError, ValueError, AttributeError):
        pass
    return apply_one(root, node_id, src, run_checks=run_checks, dry_run=True, echo=lambda *a, **k: None)


def reproduction_feedback(dag: Dag, node_id: str, results_root: Path) -> dict:
    """A node's reproduction checks evaluated on candidate results (files named like the committed ones, in
    results_root). Expected values still come from the node's own check parameters; nothing is written."""
    from types import SimpleNamespace

    from checks._framework import module
    node = dag.nodes.get(node_id)
    if node is None:
        return {"node": node_id, "error": "unknown node"}
    check = module("reproduction/recorded_value")
    ctx = SimpleNamespace(dag=SimpleNamespace(root=results_root))
    rows = []
    for c in node.checks:
        if c.kind != "reproduction":
            continue
        params = dict(c.params)
        params["results"] = Path(params["results"]).name
        if isinstance(params.get("expect"), dict) and params["expect"].get("results"):
            params["expect"] = dict(params["expect"], results=Path(params["expect"]["results"]).name)
        r = check.run(node, params, ctx)
        ev = r.evidence or {}
        row = {"name": c.name, "outcome": r.outcome, "summary": r.summary, "value": ev.get("value"),
               "expect": ev.get("expect"), "op": params.get("op", "approx"), "rel_tol": params.get("rel_tol", 0.01)}
        # the expected value must be the frozen one: compare with what the committed results give
        frozen = check.run(node, dict(c.params), SimpleNamespace(dag=dag)).evidence or {}
        if frozen.get("expect") is not None and ev.get("expect") is not None and frozen["expect"] != ev["expect"]:
            row.update(outcome="error", summary=f"the candidate's expected value {ev['expect']} differs from the "
                                                f"frozen one {frozen['expect']}; candidates cannot change claims")
        rows.append(row)
    passed = sum(r["outcome"] == "pass" for r in rows)
    return {"node": node_id, "passed": passed, "of": len(rows), "checks": rows}
