"""The review-site link: paper theorems become open nodes, verdicts are computed, the export carries them."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from dagtool import papers
from dagtool.evidence import write_evidence
from dagtool.hashing import input_hash
from dagtool.model import load_dag
from dagtool.status import check_files, compute
from dagtool.verdict import verdict
from checks._kinds import LEAN_KINDS
from dagtool.legacy import DEFAULT_TEST

REPO = Path(__file__).resolve().parents[1]
SERVER = "https://review.example"


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "dag" / "schema").mkdir(parents=True)
    shutil.copy(REPO / "dag" / "schema" / "node.schema.json", tmp_path / "dag" / "schema")
    (tmp_path / "requirements.txt").write_text("numpy==1\n")
    return tmp_path


def node(root, id, kind="theorem", deps=(), checks=(), **extra):
    data = {"id": id, "kind": kind, "title": f"node {id}", "statement": f"statement of {id}",
            "depends_on": [{"node": d, "kind": k} for d, k in deps], "checks": list(checks), **extra}
    path = root / "dag" / "nodes" / f"{id}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def evidence(root, node_id, kind, outcome="pass", grants=None):
    dag = load_dag(root)
    spec = next((c for c in dag.nodes[node_id].checks if c.name == kind), None)
    test = spec.test if spec else DEFAULT_TEST[kind]
    ih, _ = input_hash(dag, dag.nodes[node_id], {}, check_files(root, test), uses_lean=kind in LEAN_KINDS)
    write_evidence(dag, node_id, kind, {
        "node": node_id, "test": test, "kind": kind, "name": kind, "params": {},
        "result": {"outcome": outcome, "grants": grants, "domain": "test", "summary": "", "evidence": {}},
        "input_hash": ih})


def theorem(tid="paper.p_abc.theorem_1_error_bound", **kw):
    t = {"id": tid, "paper_id": "p_abc", "module_id": "m_1", "paper_title": "A transferred paper",
         "title": "Theorem 1: error bound", "summary": "The error is small.", "statement_md": "**Theorem 1.** ...",
         "quotes": [{"page": 4, "text": "Theorem 1. The error is at most ε for all t ≥ 0.", "verified": True}],
         "pages": [4], "withdrawn": False}
    t.update(kw)
    return t


def verdicts(root):
    dag = load_dag(root)
    st = compute(dag)
    return {i: verdict(dag, i, st) for i in dag.nodes}


def test_pull_adds_open_nodes_that_validate(repo):
    node(repo, "core.base", kind="core")
    written = papers.pull(load_dag(repo), SERVER, theorems=[theorem(), theorem("paper.p_abc.lemma_2", title="Lemma 2")])
    assert [p.relative_to(repo).as_posix() for p in written] == [
        "dag/nodes/papers/p_abc/paper.p_abc.theorem_1_error_bound.yaml", "dag/nodes/papers/p_abc/paper.p_abc.lemma_2.yaml"]
    dag = load_dag(repo)   # schema-validated
    n = dag.nodes["paper.p_abc.theorem_1_error_bound"]
    assert n.kind == "theorem" and n.area == "papers/p_abc" and not n.checks
    assert n.statement.startswith("Theorem 1. The error is at most ε")
    assert n.raw["paper"] == {"server": SERVER, "theorem_id": n.id, "paper_id": "p_abc", "module_id": "m_1",
                              "paper_title": "A transferred paper", "pages": [4]}
    assert verdicts(repo)[n.id]["state"] == "open"
    assert verdicts(repo)[n.id]["reason"] == "waiting for a proposal"


def test_pull_is_idempotent_and_keeps_edits(repo):
    papers.pull(load_dag(repo), SERVER, theorems=[theorem()])
    path = repo / "dag/nodes/papers/p_abc/paper.p_abc.theorem_1_error_bound.yaml"
    edited = yaml.safe_load(path.read_text()) | {"checks": [{"test": "numerical/hamsim_accuracy"}]}
    path.write_text(yaml.safe_dump(edited, sort_keys=False, allow_unicode=True))
    again = papers.pull(load_dag(repo), SERVER, theorems=[theorem(title="Renamed upstream")])
    assert again == [] and yaml.safe_load(path.read_text())["checks"] == [{"test": "numerical/hamsim_accuracy"}]


def test_pull_skips_bad_ids_withdrawn_and_nodes_that_already_cite_the_theorem(repo):
    node(repo, "hamsim.moved", paper={"theorem_id": "paper.p_abc.theorem_1_error_bound"})
    out = papers.pull(load_dag(repo), SERVER, theorems=[
        theorem(), theorem("../../etc"), theorem("paper.p_abc.gone", withdrawn=True)])
    assert out == []


def test_statement_falls_back_when_nothing_was_quoted():
    assert papers.statement_of(theorem(quotes=[])) == "**Theorem 1.** ..."
    assert papers.statement_of(theorem(quotes=[], statement_md="", summary="")) == "Theorem 1: error bound"


def test_verdicts(repo):
    node(repo, "def.d", kind="definition")
    node(repo, "core.c", kind="core", deps=[("def.d", "uses")], checks=[{"test": "lean/proof"}])
    node(repo, "t.proved", deps=[("core.c", "uses")], checks=[{"test": "lean/proof"}, {"test": "scaling/bilinear_formula"}])
    node(repo, "t.refuted", checks=[{"test": "refuter/qsvt_exceeds_gqsp_formulas"}])
    node(repo, "t.broken", deps=[("t.refuted", "uses")], checks=[{"test": "numerical/hamsim_accuracy"}])
    node(repo, "t.waiting", deps=[("t.open_parent", "uses")], checks=[{"test": "numerical/hamsim_accuracy"}])
    node(repo, "t.open_parent")
    evidence(repo, "core.c", "lean", grants="proved")
    evidence(repo, "t.proved", "lean", grants="proved")
    evidence(repo, "t.proved", "scaling", grants="empirical")
    evidence(repo, "t.refuted", "refuter", outcome="fail", grants="refuted")
    evidence(repo, "t.broken", "numerical", grants="empirical")
    evidence(repo, "t.waiting", "numerical", grants="empirical")
    v = verdicts(repo)
    assert v["t.proved"]["state"] == "verified" and v["t.proved"]["methods"] == ["lean", "scaling"]
    assert v["t.proved"]["core_support"] == 2 and v["t.proved"]["core_nodes"] == ["core.c", "def.d"]
    assert v["t.refuted"]["state"] == "rejected" and v["t.refuted"]["methods"] == ["refuter"]
    assert v["t.broken"]["state"] == "rejected" and "t.refuted" in v["t.broken"]["reason"]
    assert v["t.waiting"]["state"] == "open" and v["t.waiting"]["methods"] == ["numerical"]
    assert v["t.open_parent"]["state"] == "open" and v["t.open_parent"]["reason"] == "no passing check yet"
    # a rejection says how it failed, not only that it did
    assert v["t.refuted"]["label"] == "Counterexample found"
    assert v["t.broken"]["label"] == "Relies on a claim that does not pass"
    assert "counterexample found" in v["t.broken"]["explain"]
    assert v["t.proved"]["label"] == "Verified" and v["t.waiting"]["label"] == "Open"


def test_rejection_labels_name_the_check_kind():
    from dagtool.verdict import REJECTION, rejection
    label, why = rejection(["scaling"])
    assert label == "Does not pass scaling tests" and "large constant" in why
    assert rejection(["reproduction"])[0] == "Does not reproduce" and "unstated settings" in rejection(["reproduction"])[1]
    label, why = rejection(["scaling", "refuter"])                      # the most decisive kind names it
    assert label == "Counterexample found" and "does not pass scaling tests" in why
    from checks._kinds import CHECK_KINDS
    refuting = {"lean", "refuter", "finite", "symbolic", "numerical", "translation", "tool", "reproduction", "scaling"}
    assert rejection(["lean", "refuter"])[0] == "Disproved in Lean"
    assert refuting <= {k for k, _, _ in REJECTION} and {k for k, _, _ in REJECTION} <= set(CHECK_KINDS)


def test_export_carries_verdict_paper_and_checks(repo):
    papers.pull(load_dag(repo), SERVER, theorems=[theorem()])
    node(repo, "t.other", checks=[{"test": "numerical/hamsim_accuracy"}])
    data = json.loads(json.dumps(papers.export(load_dag(repo), circuits=False), default=str))
    by_id = {n["id"]: n for n in data["nodes"]}
    paper_node = by_id["paper.p_abc.theorem_1_error_bound"]
    assert paper_node["verdict"]["state"] == "open" and paper_node["paper"]["paper_id"] == "p_abc"
    assert by_id["t.other"]["checks"] == [{"test": "numerical/hamsim_accuracy", "kind": "numerical", "name": "numerical"}]
    assert data["meta"]["format"] == "mbqc-dag-v1" and "branch" in data["meta"]



def test_withdraw_removes_a_rejected_papers_theorems_parts_and_files(repo):
    papers.pull(load_dag(repo), SERVER, theorems=[theorem(), theorem("paper.p_abc.lemma_2", title="Lemma 2"),
                                                  theorem("paper.p_xyz.kept", paper_id="p_xyz")])
    part = "paper.p_abc.theorem_1_error_bound__cost"
    node(repo, part, deps=[("paper.p_abc.theorem_1_error_bound", "part_of")],
         paper={"theorem_id": part, "paper_id": "p_abc"})
    (repo / "dag" / "predicates").mkdir(parents=True)
    (repo / "dag" / "predicates" / f"{part}.py").write_text("def bound(k):\n    return k\n")
    (repo / "dag" / "evidence" / part).mkdir(parents=True)
    lean = repo / "lean" / "MBQC" / "Papers" / "P_abc" / "Lemma_2.lean"
    lean.parent.mkdir(parents=True)
    lean.write_text("theorem x : True := trivial\n")
    (lean.with_suffix("") / "Proof_2.lean").parent.mkdir()
    (lean.with_suffix("") / "Proof_2.lean").write_text("--\n")
    (repo / "lean" / "MBQC.lean").write_text("import MBQC.Core\nimport MBQC.Papers.P_abc.Lemma_2\n"
                                             "import MBQC.Papers.P_abc.Lemma_2.Proof_2\n")
    path = repo / "dag/nodes/papers/p_abc/paper.p_abc.lemma_2.yaml"
    path.write_text(path.read_text() + "lean_decl: MBQC.Papers.P_abc.Lemma_2.lemma_two\n")

    out = papers.withdraw(load_dag(repo), [{"paper_id": "p_abc"}], dry_run=True)
    assert len(out["removed"]) == 3 and path.exists()                     # a dry run removes nothing
    out = papers.withdraw(load_dag(repo), [{"paper_id": "p_abc"}, {"paper_id": "p_none"}])
    assert sorted(r["node"] for r in out["removed"]) == sorted(["paper.p_abc.theorem_1_error_bound", "paper.p_abc.lemma_2", part])
    dag = load_dag(repo)
    assert set(dag.nodes) == {"paper.p_xyz.kept"}
    assert not (repo / "dag" / "predicates" / f"{part}.py").exists() and not (repo / "dag" / "evidence" / part).exists()
    assert not lean.exists() and not lean.with_suffix("").exists() and not (repo / "dag/nodes/papers/p_abc").exists()
    assert (repo / "lean" / "MBQC.lean").read_text() == "import MBQC.Core\n"
    assert papers.pull(load_dag(repo), SERVER, theorems=[theorem(withdrawn=True)]) == []


def test_withdraw_keeps_a_paper_other_nodes_rely_on(repo):
    papers.pull(load_dag(repo), SERVER, theorems=[theorem()])
    node(repo, "core.user", kind="core", deps=[("paper.p_abc.theorem_1_error_bound", "uses")])
    out = papers.withdraw(load_dag(repo), [{"paper_id": "p_abc"}])
    assert out["removed"] == [] and "core.user" in out["kept"][0]["reason"]
    assert "paper.p_abc.theorem_1_error_bound" in load_dag(repo).nodes
