"""The OP1 nodes quote their Lean verbatim, so a reviewer's approval is pinned to the Lean they read."""

from __future__ import annotations

import re

from dagtool.model import load_dag

LEAN_BLOCK = re.compile(r"^Lean \((formal/[^)]+\.lean)\):\n\n(.+)\Z", re.M | re.S)


def formal_nodes():
    dag = load_dag()
    return dag, [n for n in dag.nodes.values() if "formal" in n.tags]


def test_every_formal_node_quotes_lean_that_is_in_the_file():
    dag, nodes = formal_nodes()
    assert len(nodes) >= 7
    for n in nodes:
        m = LEAN_BLOCK.search(n.statement)
        assert m, f"{n.id}: the statement has no 'Lean (formal/...):' block"
        path, quoted = m.group(1), m.group(2).rstrip() + "\n"
        assert path in n.code, f"{n.id}: {path} is quoted but not in code"
        text = (dag.root / path).read_text(encoding="utf-8")
        assert quoted in text, f"{n.id}: the quoted Lean is not in {path} as written; update the node (this voids its review)"


def test_the_deliverable_rests_on_every_op1_definition():
    dag, nodes = formal_nodes()
    defs = {n.id for n in nodes if n.kind == "definition"}
    assert defs <= dag.ancestors("op1.cluster_from_hexagonal")
