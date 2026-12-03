"""
dagtool — validate, run and inspect the theorem DAG.

    dagtool validate                     schema, ids, edges, cycles, converters
    dagtool run [--stale] [--node ID]... [--kind TYPE|TEST]... [--quick]
                                         run checks and write dag/evidence/
    dagtool tests [TYPE] [--json]        every test in checks/: its id and what it checks
    dagtool test TYPE/NAME [--node ID] [--params JSON] [--quick]
                                         run one test once and print the result (writes nothing)
    dagtool new-test TYPE NAME           start a test: copy checks/_template.py to checks/TYPE/NAME.py
    dagtool readmes [--check]            regenerate the test tables in checks/**/README.md from the docstrings
    dagtool status [--json] [--node ID]  computed status of every node
    dagtool show ID                      one node: statement, edges, evidence, flags
    dagtool queue [-n N]                 human review queue, most valuable first
    dagtool review ID --reviewer NAME --decision approve|reject [--notes TEXT]
    dagtool repro [--node ID]... [--kind K]...   re-run checks, compare verdicts
    dagtool render [--out PATH]          the theorem browser (self-contained HTML)
    dagtool report [--out DIR] [--id ID] per-paper verification reports (dag/reports/*.yaml + live evidence)
    dagtool summary [--before F] [--ran F] [--browser-url U]   Markdown report for CI
    dagtool check                        CI gate: exit 1 on stale evidence, failures or bad edges
    dagtool pull-papers [--server URL]   add open theorems from the review site as dag/nodes/papers/
    dagtool withdraw-papers [--server URL] [--dry-run]   remove the theorems of papers rejected on the site
    dagtool export [--out PATH]          computed DAG as JSON (nodes, edges, status, verdicts)
    dagtool open-theorems [--json] [--count]   open paper theorems and what a proposal for each must contain
    dagtool proof-targets [--json] [--node ID]   formalized theorems, their Lean proofs, and what another needs
    dagtool feedback --proposal DIR      every check on a proposal, then restore everything (nothing changes)
    dagtool feedback --node ID --results-root DIR   a node's reproduction checks on candidate results
    dagtool verdict-report ID [--feedback FILE] [--circuit QASM --compiler NAME]
                                         the verdict report for one theorem (JSON; writes nothing)
    dagtool enhance-targets [--json] [--node ID] [--target NAME]   enhancement targets, references and the toolbox
    dagtool enhance-feedback --target NAME --candidate DIR [--metric N]   score a cheaper construction (JSON report)
    dagtool tighten-targets [--json] [--node ID]   formalized theorems a stronger variant can be proposed for
    dagtool apply-proposals DIR          apply proposals that pass (the proposals gate runs this)
    dagtool proposal-paths < FILES       fail if a changed path is not proposals/<node>/<allowed file>
    dagtool lean-check FILE              scan and compile one Lean file under lean/MBQC/Papers/
    dagtool heldout keygen | seal ID VALUE [--note T] | list   sealed expected values (HELDOUT_KEY)
    dagtool tool NAME --args JSON        run one pinned tool (Stim, gridsynth, Qualtran, Azure RE...) and print it
    dagtool suite-policy [--json]        what a proposal's test suite must and may contain (dag/suites/policy.yaml)
    dagtool suite-diff OLD NEW           added / removed / tightened / loosened / modified checks between two suites

Run from the repository root (or pass --root).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .model import DagError, load_dag


def _status(dag):
    from .status import compute
    return compute(dag)


def cmd_validate(dag, args):
    from .status import edge_convention_conflicts
    print(f"ok: {len(dag.nodes)} nodes, {len(dag.edges)} edges, no cycles")
    for e, left in edge_convention_conflicts(dag):
        acknowledged = "convention_mismatch" in dag.nodes[e.dst].acknowledged
        level = "info" if e.kind == "variant_of" or acknowledged else "warn"
        print(f"  {level}: {e.src} -> {e.dst} ({e.kind}) conventions differ: {left}")
    return 0


def cmd_run(dag, args):
    from .evidence import prune
    from .runner import plan, run
    for f in prune(dag):
        print(f"removed evidence of a check that no longer exists: {f.relative_to(dag.root)}")
    planned = plan(dag, node_ids=set(args.node or []), kinds=set(args.kind or []), only_stale=args.stale)
    if not planned:
        print("nothing to run: all evidence is fresh")
        if args.report:
            Path(args.report).write_text("[]\n", encoding="utf-8")
        return 0
    records = run(dag, planned, quick=args.quick)
    if args.report:
        reasons = {(p.node.id, p.spec.name): p.reason for p in planned}
        Path(args.report).write_text(json.dumps([
            {"node": r["node"], "check": r["name"], "kind": r["kind"], "reason": reasons[(r["node"], r["name"])],
             "outcome": r["result"]["outcome"], "grants": r["result"]["grants"], "summary": r["result"]["summary"],
             "seconds": r["provenance"]["seconds"]} for r in records], indent=1) + "\n", encoding="utf-8")
    bad = [r for r in records if r["result"]["outcome"] == "error"]
    for r in bad:
        print(f"ERROR {r['node']} :: {r['name']}: {r['result']['summary']}", file=sys.stderr)
    return 1 if bad else 0


def cmd_status(dag, args):
    from .status import summary_counts
    st = _status(dag)
    if args.json:
        out = {i: {"truth": s.display_truth, "own_truth": s.own_truth, "last_truth": s.last_truth,
                   "domain": s.own_domain,
                   "faithfulness": s.eff_faith, "own_faithfulness": s.own_faith, "frontier": s.frontier,
                   "stale": s.stale, "upstream_stale": s.upstream_stale,
                   "flags": [f.__dict__ for f in s.flags]} for i, s in st.items()}
        print(json.dumps(out, indent=1))
        return 0
    ids = args.node or dag.topo_order()
    w = max(len(i) for i in ids)
    print(f"{'node':{w}s}  {'truth':14s} {'faithfulness':14s} notes")
    for i in ids:
        s = st[i]
        notes = []
        if s.stale:
            notes.append("STALE")
        elif s.upstream_stale:
            notes.append("upstream stale")
        if s.frontier:
            notes.append(f"frontier: {', '.join(s.frontier)}")
        warns = [f.code for f in s.flags if f.level == "warn" and f.code not in ("stale", "broken")]
        if warns:
            notes.append("flags: " + ", ".join(sorted(set(warns))))
        print(f"{i:{w}s}  {s.display_truth:14s} {s.eff_faith:14s} {'; '.join(notes)}")
    c = summary_counts(st)
    print(f"\ntruth: {c['truth']}\nfaithfulness: {c['faithfulness']}")
    return 0


def cmd_show(dag, args):
    if args.id not in dag.nodes:
        print(f"unknown node {args.id}", file=sys.stderr)
        return 2
    n, s = dag.nodes[args.id], _status(dag)[args.id]
    print(f"{n.id}  [{n.kind}{', layer ' + n.layer if n.layer else ''}]  {n.title}\n")
    print(f"  {n.statement.strip()}\n")
    print(f"  truth: {s.display_truth} (own: {s.own_truth}{', on ' + s.own_domain if s.own_domain else ''})")
    print(f"  faithfulness: {s.eff_faith} (own: {s.own_faith}; required checks: {s.faith_required or 'none'}"
          f"{'; missing ' + str(s.faith_missing) if s.faith_missing else ''})")
    if s.frontier:
        print(f"  frontier: {', '.join(s.frontier)}")
    print(f"  statement hash: {s.statement_hash}")
    for e in dag.parents(n.id, kinds=("uses", "assumes", "instantiates", "variant_of")):
        print(f"  <- {e.kind:12s} {e.src}")
    for e in dag.children(n.id, kinds=("uses", "assumes", "instantiates", "variant_of")):
        print(f"  -> {e.kind:12s} {e.dst}")
    for ev in s.evidence:
        print(f"  evidence {ev.name:14s} {ev.outcome:5s} {ev.grants or '':10s} {'' if ev.fresh else 'STALE '}{ev.summary}")
    for f in s.flags:
        print(f"  {f.level}: {f.code}: {f.message}")
    return 0


def cmd_queue(dag, args):
    st = _status(dag)
    rows = sorted((s for s in st.values() if s.queue_score > 0), key=lambda s: (-s.queue_score, s.id))
    print(f"{'score':>6s}  {'node':40s} {'own faith':14s} {'desc':>4s}  why")
    for s in rows[: args.n]:
        n = dag.nodes[s.id]
        why = [f.code for f in s.flags if f.level == "warn"]
        if n.needs_human_review and s.own_faith != "human_reviewed":
            why.insert(0, f"{n.kind} needs review")
        print(f"{s.queue_score:6.0f}  {s.id:40s} {s.own_faith:14s} {s.descendants:4d}  {', '.join(why)}")
    return 0


def cmd_review(dag, args):
    from .evidence import Review, append_review
    from .hashing import statement_hash
    if args.id not in dag.nodes:
        print(f"unknown node {args.id}", file=sys.stderr)
        return 2
    n = dag.nodes[args.id]
    h = statement_hash(n)
    print(f"Reviewing {n.id}: {n.title}\n\n  {n.statement.strip()}\n")
    if n.statement_tex:
        print(f"  TeX: {n.statement_tex.strip()}\n")
    print(f"  conventions: {n.conventions.as_dict() or 'none'}")
    defs = sorted(a for a in dag.ancestors(n.id) if dag.nodes[a].kind == "definition")
    for d in defs:
        print(f"  rests on definition {d}: {dag.nodes[d].statement.strip()}")
    print(f"\n  statement hash: {h}")
    path = append_review(dag, n.id, Review(reviewer=args.reviewer, date=args.date or "", statement_hash=h,
                                           decision=args.decision, notes=args.notes or ""))
    print(f"recorded {args.decision} in {path.relative_to(dag.root)}")
    return 0


def cmd_repro(dag, args):
    from .runner import plan, repro
    planned = plan(dag, node_ids=set(args.node or []), kinds=set(args.kind or []))
    diffs = repro(dag, planned, quick=args.quick)
    return 1 if diffs else 0


def cmd_summary(dag, args):
    from .summary import markdown
    before = json.loads(Path(args.before).read_text(encoding="utf-8")) if args.before and Path(args.before).exists() else None
    ran = json.loads(Path(args.ran).read_text(encoding="utf-8")) if args.ran and Path(args.ran).exists() else None
    print(markdown(dag, before=before, ran=ran, browser_url=args.browser_url))
    return 0


def cmd_report(dag, args):
    from .report import ReportError, write_reports
    out = Path(args.out) if args.out else dag.root / "dag" / "build" / "reports"
    try:
        for path in write_reports(dag, out, args.id):
            print(f"wrote {path}")
    except ReportError as e:
        print(f"report: {e}", file=sys.stderr)
        return 2
    return 0


def cmd_render(dag, args):
    from .render import render
    out = Path(args.out) if args.out else dag.root / "dag" / "build" / "index.html"
    render(dag, out)
    print(f"wrote {out}")
    return 0


def cmd_check(dag, args):
    """CI gate."""
    from .summary import regressions
    st = _status(dag)
    problems = []
    if args.before and Path(args.before).exists():
        before = json.loads(Path(args.before).read_text(encoding="utf-8"))
        for i, was, now in regressions(st, before, dag):
            problems.append(f"{i}: regression: truth went from {was} to {now} in this run")
    problems += _check_tests(dag)
    for i, s in st.items():
        if s.stale:
            problems.append(f"{i}: stale evidence (run `dagtool run --stale`)")
        for f in s.flags:
            if f.code in ("check_failed", "mutation_survived", "missing_evidence"):
                problems.append(f"{i}: {f.code}: {f.message}")
            if f.code == "convention_mismatch" and f.level == "warn" and not args.allow_convention_warnings:
                problems.append(f"{i}: {f.code}: {f.message}")
    for p in problems:
        print(p)
    print(f"{len(problems)} problem(s)")
    return 1 if problems else 0


def _check_tests(dag) -> list[str]:
    """Every check names an existing test, with params its schema accepts."""
    from checks._framework import discover, validate
    tests, out = discover(), []
    for node in dag.nodes.values():
        for c in node.checks:
            if c.test not in tests:
                out.append(f"{node.id}: unknown_test: {c.test} (no file checks/{c.test}.py)")
                continue
            out += [f"{node.id}: invalid_params: {c.name} ({c.test}): {e}" for e in validate(c.test, c.params)]
    return out


def cmd_tests(dag, args):
    from checks._framework import discover
    rows = [t for t in discover().values() if not args.type or t.type == args.type]
    if args.json:
        print(json.dumps([{"id": t.id, "type": t.type, "summary": t.summary, "path": t.path.relative_to(dag.root).as_posix(),
                           "required": t.required, "params": t.params, "sections": t.sections} for t in rows],
                         indent=1, ensure_ascii=False))
        return 0
    used = {}
    for n in dag.nodes.values():
        for c in n.checks:
            used[c.test] = used.get(c.test, 0) + 1
    width = max((len(t.id) for t in rows), default=0)
    for t in sorted(rows, key=lambda t: t.id):
        print(f"{t.id:<{width}}  {t.summary}  [{used.get(t.id, 0)} use(s)]")
    print(f"{len(rows)} test(s); `dagtool test <id> --node <node>` runs one, checks/<type>/README.md explains each type")
    return 0


def cmd_test(dag, args):
    from checks._framework import Context, info, run
    from .model import Node
    try:
        info(args.test)
    except KeyError as e:
        print(e, file=sys.stderr)
        return 2
    if args.node:
        if args.node not in dag.nodes:
            print(f"unknown node {args.node}", file=sys.stderr)
            return 2
        node = dag.nodes[args.node]
        spec = next((c for c in node.checks if c.test == args.test and (not args.name or c.name == args.name)), None)
        params = json.loads(args.params) if args.params else (spec.params if spec else {})
    else:
        node = Node(id="(dagtool test)", kind="theorem", title="", statement="", path=dag.root)
        params = json.loads(args.params or "{}")
    result = run(args.test, node, params, Context(dag=dag, quick=args.quick))
    out = result.to_dict()
    if not args.full:
        out["evidence"] = {k: v for k, v in out["evidence"].items() if len(json.dumps(v, default=str)) < 400}
    print(json.dumps({"test": args.test, "node": node.id, "params": params, **out}, indent=1, default=str,
                     ensure_ascii=False))
    return 0 if result.outcome in ("pass", "skip") else 1


def cmd_new_test(dag, args):
    import re as _re

    from checks._kinds import CHECK_KINDS
    if args.type not in CHECK_KINDS:
        print(f"{args.type!r} is not a test type; one of {sorted(CHECK_KINDS)} (a new type also needs a row in "
              "checks/_kinds.py and a folder README)", file=sys.stderr)
        return 2
    if not _re.fullmatch(r"[a-z][a-z0-9_]*", args.name):
        print("a test name is lowercase letters, digits and '_'", file=sys.stderr)
        return 2
    path = dag.root / "checks" / args.type / f"{args.name}.py"
    if path.exists():
        print(f"{path.relative_to(dag.root)} already exists", file=sys.stderr)
        return 1
    text = (dag.root / "checks" / "_template.py").read_text(encoding="utf-8").replace("TYPE/NAME", f"{args.type}/{args.name}")
    path.write_text(text.replace("checks/TYPE/NAME.py", f"checks/{args.type}/{args.name}.py"), encoding="utf-8")
    print(f"wrote {path.relative_to(dag.root)}: fill in the docstring, PARAMS and run(), then `dagtool readmes`")
    return 0


def cmd_readmes(dag, args):
    from .readmes import readmes
    changed = readmes(dag.root, write=not args.check)
    for p in changed:
        print(("out of date: " if args.check else "updated ") + p.relative_to(dag.root).as_posix())
    if args.check and changed:
        print("run `dagtool readmes` to regenerate the tables", file=sys.stderr)
        return 1
    print(f"{len(changed)} README(s) {'out of date' if args.check else 'updated'}")
    return 0


def cmd_pull_papers(dag, args):
    import urllib.error

    from .papers import pull
    try:
        written = pull(dag, args.server, dry_run=args.dry_run)
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"could not read open theorems from {args.server}: {e}", file=sys.stderr)
        return 1
    for p in written:
        print(("would add " if args.dry_run else "added ") + p.relative_to(dag.root).as_posix())
    print(f"{len(written)} new paper theorem(s)")
    return 0


def cmd_withdraw_papers(dag, args):
    import urllib.error

    from .papers import fetch_rejected, withdraw
    try:
        rejected = fetch_rejected(args.server)
    except urllib.error.HTTPError as e:
        if e.code == 404:          # a site without a paper gate: nothing is ever rejected
            print("the site has no paper gate; nothing to withdraw")
            return 0
        print(f"could not read rejected papers from {args.server}: {e}", file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"could not read rejected papers from {args.server}: {e}", file=sys.stderr)
        return 1
    out = withdraw(dag, rejected, dry_run=args.dry_run)
    if args.json:
        print(json.dumps(out, indent=1))
        return 0
    for r in out["removed"]:
        print(("would remove " if args.dry_run else "removed ") + r["node"])
    for k in out["kept"]:
        print(f"kept {len(k['nodes'])} node(s) of rejected paper {k['paper_id']}: {k['reason']}")
    print(f"{len(out['removed'])} node(s) of rejected papers removed")
    return 0


def cmd_export(dag, args):
    from .papers import export
    text = json.dumps(export(dag, circuits=not args.no_circuits), ensure_ascii=False, default=str)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)
    return 0


def cmd_open_theorems(dag, args):
    from . import proposals as pr
    todo = pr.open_theorems(dag, only=set(args.node or []) or None)
    if args.count:
        print(len(todo))
    elif args.json:
        print(json.dumps([pr.describe(dag, n, sources=bool(args.node)) for n in todo], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(n.id for n in todo) or "nothing open")
    return 0


def cmd_heldout(dag, args):
    from checks._shared import heldout as ho
    if args.action == "keygen":
        print(ho.keygen())
        print("Store it as the repository secret HELDOUT_KEY (Settings → Secrets and variables → Actions); "
              "keep a copy offline. It is not written anywhere.", file=sys.stderr)
        return 0
    if args.action == "list":
        print("\n".join(ho.ids(dag.root)) or "no held-out values")
        return 0
    if len(args.rest) != 2:
        print("usage: dagtool heldout seal ID VALUE [--note TEXT]", file=sys.stderr)
        return 2
    try:
        path = ho.seal(dag.root, args.rest[0], float(args.rest[1]), note=args.note or "")
    except (ho.HeldOutUnavailable, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    print(f"sealed {args.rest[0]} -> {path.relative_to(dag.root).as_posix()}; reference it as "
          f"expect: {{heldout: {args.rest[0]}}}")
    return 0


def cmd_tool(dag, args):
    from checks.tool._run import adapter
    fn, versions = adapter(args.name, dag.root)
    out = {**fn(json.loads(args.args)), "versions": versions()}
    print(json.dumps(out, indent=1, default=str))
    return 0


def cmd_suite_policy(dag, args):
    from .proposals import _suite_brief
    data = _suite_brief(dag.root)
    if args.json:
        print(json.dumps(data, indent=1, ensure_ascii=False))
    else:
        print(f"always added: {', '.join(data['required'])}")
        for name, spec in data["claim_types"].items():
            need = "; ".join(" or ".join(g) for g in spec.get("require_one_of", []))
            print(f"{name}: needs {need}; may use {', '.join(spec['allowed'])} — {spec['describe']}")
    return 0


def cmd_suite_diff(dag, args):
    from .suites import suite_diff

    def load(p):
        return json.loads(Path(p).read_text(encoding="utf-8")) if p != "-" else None
    print(json.dumps(suite_diff(load(args.old), load(args.new)), indent=1))
    return 0


def cmd_proof_targets(dag, args):
    from . import proposals as pr
    todo = pr.proof_targets(dag, only=set(args.node or []) or None)
    if args.json:
        print(json.dumps([pr.describe_proof(dag, n) for n in todo], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(f"{n.id}  ({len(pr.proofs_of(n))} Lean proof(s))" for n in todo) or "nothing formalized yet")
    return 0


def cmd_feedback(dag, args):
    from . import proposals as pr
    if args.proposal:
        out = pr.feedback(dag.root, Path(args.proposal).resolve(), run_checks=not args.no_checks)
        ok = out.get("accepted", False)
    elif args.node and args.results_root:
        out = pr.reproduction_feedback(dag, args.node, Path(args.results_root).resolve())
        ok = "error" not in out and out["passed"] == out["of"]
    else:
        print("use --proposal DIR, or --node ID --results-root DIR", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str))
    return 0 if ok else 1


def cmd_verdict_report(dag, args):
    from .verdict_report import build
    fb = None
    if args.feedback:
        fb = json.loads(Path(args.feedback).read_text(encoding="utf-8"))
    try:
        rep = build(dag, args.id, feedback=fb, circuit=Path(args.circuit) if args.circuit else None,
                    compiler=args.compiler, fidelity=not args.no_fidelity)
    except (KeyError, ValueError) as e:
        print(str(e).strip("'\""), file=sys.stderr)
        return 2
    text = json.dumps(rep, indent=1, ensure_ascii=False, default=str)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


def cmd_enhance_targets(dag, args):
    from .enhance import main_targets
    return main_targets(dag, args)


def cmd_enhance_feedback(dag, args):
    from .enhance import main_feedback
    return main_feedback(dag, args)


def cmd_tighten_targets(dag, args):
    from . import proposals as pr
    todo = pr.tighten_targets(dag, set(args.node) if args.node else None)
    if args.json:
        print(json.dumps([pr.describe_tighten(dag, n, sources=bool(args.node)) for n in todo], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(f"{n.id}  -> {pr.next_variant_id(dag, n)}" for n in todo) or "nothing formalized yet")
    return 0


def cmd_apply_proposals(dag, args):
    from . import proposals as pr
    rows = pr.apply(dag.root, Path(args.dir), run_checks=not args.no_checks)
    if args.report:
        Path(args.report).write_text(json.dumps(rows, indent=1, default=str) + "\n", encoding="utf-8")
    accepted = sum(bool(r.get("accepted")) for r in rows)
    print(f"{accepted} accepted, {len(rows) - accepted} rejected or skipped, {len(rows)} proposals")
    return 0


def cmd_proposal_paths(dag, args):
    from . import proposals as pr
    ok, bad = pr.proposal_paths([line for line in sys.stdin.read().splitlines() if line.strip()])
    for b in bad:
        print(f"not allowed in a proposal: {b}", file=sys.stderr)
    return 0 if ok else 1


def cmd_lean_check(dag, args):
    from .proposals import lean_check
    ok, out = lean_check(dag.root, args.file)
    print(out)
    return 0 if ok else 1


def cmd_unsplit(dag, args):
    import tempfile
    from . import proposals as pr
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "proposal.json").write_text(json.dumps({"node": args.node, "outcome": "unsplit", "reason": args.reason}))
        out = pr.apply_one(dag.root, args.node, Path(d), echo=print)
    print(json.dumps(out, indent=1))
    return 0 if out.get("accepted") else 1


def cmd_split_targets(dag, args):
    from . import proposals as pr
    todo = pr.split_targets(dag, set(args.node) if args.node else None)
    if args.json:
        print(json.dumps([pr.describe(dag, n) for n in todo], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(n.id + ("" if "open" in n.tags else "  (closed: " + ", ".join(t for t in n.tags if t in pr.NONRESULT_TAGS) + ")")
                        for n in todo) or "nothing to split")
    return 0


def cmd_bound_targets(dag, args):
    from . import proposals as pr
    todo = pr.bound_targets(dag, set(args.node) if args.node else None)
    if args.json:
        print(json.dumps([pr.describe(dag, n) for n in todo], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(n.id for n in todo) or "nothing to record")
    return 0


def cmd_improve_targets(dag, args):
    from . import proposals as pr
    todo = pr.improve_targets(dag, set(args.node) if args.node else None)
    if args.json:
        print(json.dumps([pr.describe(dag, n) for n in todo], indent=1, ensure_ascii=False, default=str))
    else:
        print("\n".join(f"{n.id}  {n.raw['bound']['quantity']} {'<=' if n.raw['bound']['direction'] == 'upper' else '>='} "
                        f"{n.raw['bound']['expression']}" for n in todo) or "nothing to improve")
    return 0


def cmd_families(dag, args):
    from . import proposals as pr
    from .status import compute
    st = compute(dag)
    rows = [{"node": n.id, "title": n.title, "truth": st[n.id].display_truth,
             "parts": [{"node": p, "title": dag.nodes[p].title, "kind": (dag.nodes[p].raw.get("paper") or {}).get("part_kind"),
                        "truth": st[p].display_truth, "faithfulness": st[p].eff_faith}
                       for p in pr.family_parts(dag, n.id) if p in dag.nodes]}
            for n in dag.nodes.values() if "family" in n.tags]
    print(json.dumps(rows, indent=1, ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="dagtool", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="repository root (default: current directory)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    p = sub.add_parser("run")
    p.add_argument("--stale", action="store_true", help="only checks whose evidence is missing or stale")
    p.add_argument("--node", action="append")
    p.add_argument("--kind", action="append")
    p.add_argument("--quick", action="store_true", help="smaller grids (evidence records a smaller domain)")
    p.add_argument("--report", help="write a JSON list of the checks that ran (for dagtool summary)")
    p = sub.add_parser("status")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    p = sub.add_parser("show")
    p.add_argument("id")
    p = sub.add_parser("queue")
    p.add_argument("-n", type=int, default=20)
    p = sub.add_parser("review")
    p.add_argument("id")
    p.add_argument("--reviewer", required=True)
    p.add_argument("--decision", choices=["approve", "reject"], required=True)
    p.add_argument("--notes")
    p.add_argument("--date")
    p = sub.add_parser("repro")
    p.add_argument("--node", action="append")
    p.add_argument("--kind", action="append")
    p.add_argument("--quick", action="store_true")
    p = sub.add_parser("summary", help="Markdown report for a CI run summary")
    p.add_argument("--before", help="`dagtool status --json` output saved before the run")
    p.add_argument("--ran", help="the JSON report written by `dagtool run --report`")
    p.add_argument("--browser-url", help="where the rendered theorem browser is published")
    p = sub.add_parser("render")
    p.add_argument("--out")
    p = sub.add_parser("report", help="per-paper verification reports")
    p.add_argument("--out", help="output folder (default dag/build/reports)")
    p.add_argument("--id", action="append", help="only this report (repeatable)")
    p = sub.add_parser("check")  # acknowledged warnings are information and pass
    p.add_argument("--allow-convention-warnings", action="store_true")
    p.add_argument("--before", help="`dagtool status --json` saved before the run; a node whose truth got weaker fails")
    from .papers import DEFAULT_SERVER
    p = sub.add_parser("pull-papers", help="add open theorems from the review site")
    p.add_argument("--server", default=DEFAULT_SERVER)
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("withdraw-papers", help="remove the theorems of papers a person rejected on the site")
    p.add_argument("--server", default=DEFAULT_SERVER)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("export", help="computed DAG as JSON")
    p.add_argument("--out")
    p.add_argument("--no-circuits", action="store_true")
    p = sub.add_parser("open-theorems", help="open paper theorems and the proposal each needs")
    p.add_argument("--json", action="store_true")
    p.add_argument("--count", action="store_true")
    p.add_argument("--node", action="append")
    p = sub.add_parser("proof-targets", help="formalized theorems that can take another Lean proof")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    p = sub.add_parser("feedback", help="run the checks on a proposal or candidate results; changes nothing")
    p.add_argument("--proposal", help="a proposal directory (proposal.json, theorem.lean)")
    p.add_argument("--node", help="with --results-root: the node whose reproduction checks to run")
    p.add_argument("--results-root", help="directory holding candidate results files")
    p.add_argument("--no-checks", action="store_true", help="validate and compile only")
    p = sub.add_parser("verdict-report", help="the verdict report for one theorem (JSON); changes nothing")
    p.add_argument("id")
    p.add_argument("--feedback", help="a proposal's feedback JSON (dagtool feedback --proposal) instead of the DAG")
    p.add_argument("--circuit", help="an OpenQASM file whose compiled resources to report")
    p.add_argument("--compiler", help="compiler for --circuit (default graphix, the naive baseline)")
    p.add_argument("--no-fidelity", action="store_true", help="skip simulating the pattern against the circuit")
    p.add_argument("--out")
    p = sub.add_parser("enhance-targets", help="enhancement targets, their reference circuits and the toolbox")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    p.add_argument("--target", action="append")
    p = sub.add_parser("enhance-feedback", help="score a cheaper construction against its target (JSON report)")
    p.add_argument("--target", required=True)
    p.add_argument("--candidate", required=True, help="directory with candidate.qasm and enhance.json")
    p.add_argument("--metric", choices=["N", "E", "M", "space"])
    p.add_argument("--out")
    p = sub.add_parser("tighten-targets", help="formalized theorems a stronger variant can be proposed for")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    p = sub.add_parser("apply-proposals", help="apply the proposals in DIR that pass")
    p.add_argument("dir")
    p.add_argument("--report")
    p.add_argument("--no-checks", action="store_true")
    sub.add_parser("proposal-paths", help="check changed paths (stdin) against the proposal allow-list")
    p = sub.add_parser("lean-check", help="scan and compile one Lean file under lean/MBQC/Papers/")
    p.add_argument("file")
    p = sub.add_parser("heldout", help="sealed expected values a proposer cannot read")
    p.add_argument("action", choices=["keygen", "seal", "list"])
    p.add_argument("rest", nargs="*")
    p.add_argument("--note")
    p = sub.add_parser("suite-policy", help="what a proposal's test suite must and may contain")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("suite-diff", help="compare two suite.json files (OLD may be '-' for none)")
    p.add_argument("old")
    p.add_argument("new")
    p = sub.add_parser("tests", help="every test in checks/")
    p.add_argument("type", nargs="?")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("test", help="run one test once and print the result (writes nothing)")
    p.add_argument("test")
    p.add_argument("--node")
    p.add_argument("--name", help="which of the node's checks, when it runs this test more than once")
    p.add_argument("--params", help="JSON params (default: the node's own params for this test)")
    p.add_argument("--quick", action="store_true")
    p.add_argument("--full", action="store_true", help="print the whole evidence, not only its small fields")
    p = sub.add_parser("new-test", help="copy checks/_template.py to checks/TYPE/NAME.py")
    p.add_argument("type")
    p.add_argument("name")
    p = sub.add_parser("readmes", help="regenerate the test tables in checks/**/README.md")
    p.add_argument("--check", action="store_true")
    p = sub.add_parser("tool", help="run one pinned tool and print its output")
    p.add_argument("name")
    p.add_argument("--args", default="{}")
    p = sub.add_parser("unsplit", help="reject a theorem split: remove its parts and reopen the theorem")
    p.add_argument("node")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("families", help="theorem families and their parts (JSON)")
    p = sub.add_parser("split-targets", help="paper theorems the splitter may split (open, or closed as a non-result)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    p = sub.add_parser("bound-targets", help="paper theorems and parts that can get a bound record (bound/holds)")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    p = sub.add_parser("improve-targets", help="bound records that hold and are the latest of their chain")
    p.add_argument("--json", action="store_true")
    p.add_argument("--node", action="append")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    sys.path[:0] = [str(root), str(root / "src")]
    try:
        dag = load_dag(root)
    except DagError as e:
        print(f"invalid DAG:\n{e}", file=sys.stderr)
        return 2
    return globals()[f"cmd_{args.cmd.replace('-', '_')}"](dag, args)


if __name__ == "__main__":
    sys.exit(main())
