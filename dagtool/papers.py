"""
papers.py — the link to the Thrust 2 review site (Modulus, genesis-thrust2-review.northcentralus.cloudapp.azure.com).

    dagtool pull-papers --server URL   add every open paper theorem as dag/nodes/papers/<paper>/<id>.yaml
    dagtool withdraw-papers --server URL   remove the theorems of papers a person rejected on the site
    dagtool export [--out FILE]        the computed DAG as JSON: what the site's Theorem DAG tab shows

When a paper is uploaded to the site it is split into modules; every theorem module becomes a theorem
with a stable id (paper.<paper id>.<title slug>). `pull-papers` adds the ones this DAG does not have yet
as nodes with no checks, so they start as `conjecture` (shown as *open*). A proposal (proposals.py) then
supplies the Lean statement, proof and `depends_on` edges into the core; CI computes the status and publishes
`export` as dag.json on GitHub Pages, which the site reads. Existing node files are never overwritten,
so edits made here are kept. Neither direction needs a secret.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

import yaml

from .model import Dag

DEFAULT_SERVER = "https://genesis-thrust2-review.northcentralus.cloudapp.azure.com"
STATEMENT_LIMIT = 6000


def _request(url: str, timeout: float = 60) -> bytes:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "dagtool"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:   # noqa: S310 (https URL given by the operator)
        return resp.read()


def fetch_open_theorems(server: str) -> list[dict]:
    return json.loads(_request(server.rstrip("/") + "/api/theorems?state=open"))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "paper"


def statement_of(t: dict) -> str:
    """The verbatim statement when the extraction quoted it, else the module's write-up."""
    quotes = [q.get("text", "").strip() for q in t.get("quotes") or [] if q.get("text", "").strip()]
    verified = [q.get("text", "").strip() for q in t.get("quotes") or [] if q.get("verified") and q.get("text", "").strip()]
    text = "\n\n".join(verified or quotes) or (t.get("statement_md") or "").strip() or (t.get("summary") or "").strip()
    text = text or t.get("title", "")
    if len(text) > STATEMENT_LIMIT:
        text = text[:STATEMENT_LIMIT].rstrip() + " …"
    return text if len(text) >= 3 else f"{text} (statement not extracted)"


def known_paper_theorems(dag: Dag) -> set[str]:
    out = set()
    for n in dag.nodes.values():
        p = n.raw.get("paper")
        if isinstance(p, dict) and p.get("theorem_id"):
            out.add(p["theorem_id"])
        if n.id.startswith("paper."):
            out.add(n.id)
    return out


def node_yaml(t: dict, server: str) -> dict:
    pages = [int(p) for p in t.get("pages") or [] if isinstance(p, int) or str(p).isdigit()]
    where = f", pages {', '.join(map(str, pages))}" if pages else ""
    paper = {"server": server.rstrip("/"), "theorem_id": t["id"], "paper_id": t["paper_id"]}
    if t.get("module_id"):
        paper["module_id"] = t["module_id"]
    if t.get("paper_title"):
        paper["paper_title"] = t["paper_title"]
    if pages:
        paper["pages"] = pages
    return {
        "id": t["id"], "kind": "theorem", "title": (t.get("title") or t["id"]).strip()[:200],
        "statement": statement_of(t),
        "description": (f"From \"{t.get('paper_title') or t['paper_id']}\"{where} on the review site. "
                        "Added by `dagtool pull-papers`; it stays open until depends_on edges and checks are added."),
        "paper": paper, "tags": ["paper", "open"],
    }


def pull(dag: Dag, server: str, theorems: list[dict] | None = None, dry_run: bool = False) -> list[Path]:
    """Write a node file for every open paper theorem this DAG does not have. Returns the files written."""
    theorems = fetch_open_theorems(server) if theorems is None else theorems
    known = known_paper_theorems(dag)
    written = []
    for t in theorems:
        tid = t.get("id", "")
        if not re.fullmatch(r"paper\.[a-z0-9_]+\.[a-z0-9_]+", tid) or tid in known or t.get("withdrawn"):
            continue
        path = dag.root / "dag" / "nodes" / "papers" / _slug(t["paper_id"]) / f"{tid}.yaml"
        if path.exists():
            continue
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(node_yaml(t, server), sort_keys=False, allow_unicode=True, width=100),
                            encoding="utf-8")
        written.append(path)
        known.add(tid)
    return written


def fetch_rejected(server: str) -> list[dict]:
    """Papers a person rejected on the site (its paper gate): [{paper_id, title, note, decided_at}]."""
    return json.loads(_request(server.rstrip("/") + "/api/gate/rejected"))


def paper_of(node) -> str | None:
    p = node.raw.get("paper")
    return p.get("paper_id") if isinstance(p, dict) else None


def withdraw(dag: Dag, rejected: list[dict], dry_run: bool = False) -> dict:
    """Remove every node that came from a rejected paper (its theorems, their parts and variants), with what the
    verifier holds for them: predicate files, evidence, proposal records and Lean files. A paper whose nodes other
    nodes rely on is left alone and reported, since removing it would break those nodes."""
    root = dag.root
    out = {"removed": [], "kept": []}
    for r in rejected:
        pid = str(r.get("paper_id") or "")
        ids = {n.id for n in dag.nodes.values() if paper_of(n) == pid}
        if not ids:
            continue
        # References the literature agent attached to these theorems: drop the edges, and a reference left with none
        refs = {e.dst for e in dag.edges if e.src in ids and e.kind == "variant_of" and e.dst in dag.nodes
                and "reference" in dag.nodes[e.dst].tags and e.dst not in ids}
        for r_id in sorted(refs):
            r = dag.nodes[r_id]
            keep = [d for d in r.raw.get("depends_on") or [] if d.get("node") not in ids]
            if not dry_run:
                if keep:
                    raw = yaml.safe_load(r.path.read_text(encoding="utf-8"))
                    raw["depends_on"] = keep
                    r.path.write_text(yaml.safe_dump(raw, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
                else:
                    r.path.unlink(missing_ok=True)
            if not keep:
                out["removed"].append({"paper_id": pid, "node": r_id})
        users = sorted({e.dst for e in dag.edges if e.src in ids and e.dst not in ids and e.dst not in refs})
        if users:
            out["kept"].append({"paper_id": pid, "nodes": sorted(ids), "reason": "other nodes rely on them: " + ", ".join(users)})
            continue
        for i in sorted(ids):
            n = dag.nodes[i]
            files = [n.path, root / "dag" / "predicates" / f"{i}.py"]
            dirs = [root / "dag" / "evidence" / i, root / "dag" / "proposals" / i]
            mod = None
            if n.lean_decl and n.lean_decl.startswith("MBQC.Papers."):
                mod = n.lean_decl.rsplit(".", 1)[0]
                lean = root / "lean" / Path(*mod.split(".")).with_suffix(".lean")
                files.append(lean)
                dirs.append(lean.with_suffix(""))           # its extra proofs (Proof_<k>.lean)
            if not dry_run:
                for f in files:
                    f.unlink(missing_ok=True)
                for d in dirs:
                    shutil.rmtree(d, ignore_errors=True)
                if mod is not None:                          # the module and its extra proofs leave MBQC.lean
                    top = root / "lean" / "MBQC.lean"
                    lines = top.read_text(encoding="utf-8").splitlines()
                    keep = [l for l in lines if l.strip() != f"import {mod}" and not l.strip().startswith(f"import {mod}.")]
                    if keep != lines:
                        top.write_text("\n".join(keep) + "\n", encoding="utf-8")
            out["removed"].append({"paper_id": pid, "node": i})
        if not dry_run:
            folder = root / "dag" / "nodes" / "papers" / _slug(pid)
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
    return out


def _git(root: Path, *args: str) -> str:
    try:
        p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=20)
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def export(dag: Dag, circuits: bool = True) -> dict:
    from .render import build_data
    data = build_data(dag, circuits=circuits)
    meta = data["meta"]
    meta["repo"] = os.environ.get("GITHUB_REPOSITORY") or _git(dag.root, "config", "--get", "remote.origin.url")
    meta["branch"] = os.environ.get("GITHUB_REF_NAME") or _git(dag.root, "rev-parse", "--abbrev-ref", "HEAD")
    meta["format"] = "mbqc-dag-v1"
    return data
