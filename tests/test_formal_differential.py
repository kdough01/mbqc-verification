"""The formal_* differential tests: the simulation itself, and each test's verdict with Lean's output stood in for.

CI runs the tests against Lean (formal/). Here a Python stand-in prints what the Lean definitions compute, written
from the Lean source; each test must pass on it, and fail when the stand-in is broken the way a wrong definition
would be. The stand-in for the OP1 protocol also exercises the whole construction in the stabilizer simulation.
"""

from __future__ import annotations

import itertools
import random
from types import SimpleNamespace

import pytest

stim = pytest.importorskip("stim")

from checks._shared import graph_states as gs  # noqa: E402
from checks.differential import (_formal_eval as fe, formal_coordinates, formal_graph_rules, formal_grid,  # noqa: E402
                                 formal_lattice, formal_patch_runs, formal_protocol, formal_realizes)

CTX = SimpleNamespace(root=None, cache={})


# --------------------------------------------------------------------------- a stand-in for Lean's definitions

def lean_name(p) -> int:
    """Any injective labelling of sites stands in for Encodable.encode."""
    i, j, s = p
    z = lambda x: 2 * x if x >= 0 else -2 * x - 1
    a, b = z(i), z(j)
    return ((a + b) * (a + b + 1) // 2 + b) * 2 + s


def lean_hex_up(p, q) -> bool:          # GraphState.hexUp, as written in LatticePatch.lean
    return p[2] == 1 and q[2] == 0 and (q[0] - p[0], q[1] - p[1]) in [(0, 0), (1, 0), (0, 1)]


def lean_hex_adj(p, q) -> bool:
    return lean_hex_up(p, q) or lean_hex_up(q, p)


def lean_pt(p):
    return (3 * p[0] + p[2], 3 * p[1] + p[2])


def dump(g: gs.Graph, order) -> str:
    alive = [v for v in order if v in g.adj]
    es = [f"{x}-{y}" for x in alive for y in alive if x < y and y in g.adj[x]]
    return ",".join(map(str, alive)) + "|" + ";".join(es)


def in_patch(a, b, p) -> bool:          # HexPatch.InPatch
    i, j, s = p
    return -3 <= 3 * i + s <= 6 * a - 5 and 0 <= i + 2 * j + s <= 2 * b - 1


def gad_ops(r, c):                      # HexPatch.gadOps
    gy, gv, gu = (2 * r - 1, c - r, 1), (2 * r - 1, c - r + 1, 0), (2 * r, c - r, 0)
    return [("lc", gy), ("z", gy), ("lc", gu), ("lc", gv), ("lc", gu), ("z", gv), ("z", gu)]


def lean_source(sites):
    return gs.Graph([lean_name(p) for p in sites],
                    [(lean_name(p), lean_name(q)) for p in sites for q in sites if p < q and lean_hex_adj(p, q)])


def run_ops(g: gs.Graph, ops, measure_keeps_edges=False):
    g = g.copy()
    for kind, p in ops:
        v = lean_name(p)
        if v not in g.adj:
            return None
        if kind == "lc":
            g.local_complement(v)
        elif measure_keeps_edges:
            pass
        else:
            g.delete(v)
    return g


@pytest.fixture
def lean(monkeypatch):
    """Install a stand-in for fe.run that returns `rows`."""
    def install(rows):
        monkeypatch.setattr(fe, "run", lambda ctx, body, **k: rows)
    return install


# --------------------------------------------------------------------------- the simulation

def test_local_complementation_is_the_local_clifford_exactly():
    r = random.Random(3)
    for _ in range(200):
        n = r.randint(1, 7)
        g = gs.graph_from_mask(n, r.getrandbits(n * (n - 1) // 2))
        v = r.randrange(n)
        phys = gs.Physical(g)
        phys.lc(v)
        want = g.copy()
        want.local_complement(v)
        assert phys.matches(want, exact=True)
        if g.adj[v] and len(g.adj[v]) > 1:
            assert not phys.matches(g, exact=True) or want.same_as(g)


def test_z_measurement_removes_the_vertex_up_to_paulis_for_both_outcomes():
    g = gs.graph_from_mask(4, 0b101101)
    for outcome in (False, True):
        phys = gs.Physical(g)
        phys.measure_z(1, outcome=outcome)
        want = g.copy()
        want.delete(1)
        assert phys.matches(want) and phys.measured[1] is outcome
        wrong = want.copy()
        wrong.local_complement(0)
        assert wrong.same_as(want) or not phys.matches(wrong)


def test_the_honeycomb_geometry_has_degree_three_and_matches_the_bond_list():
    for p in fe.window(2):
        nb = gs.honeycomb_neighbours(p)
        assert len(nb) == 3
        assert all(gs.honeycomb_adjacent(p, q) for q in nb)


def test_hull_counting():
    tri = [(0, 0, 0), (2, 0, 0), (0, 2, 0)]
    inside = gs.sites_in_hull(tri)
    assert set(tri) <= inside and (1, 0, 0) in inside and (3, 3, 0) not in inside


# --------------------------------------------------------------------------- graph rules

def graph_rule_rows(params, broken=False):
    rows = []
    for n, m in formal_graph_rules.cases(params.get("max_vertices", 5), params.get("random_graphs", 200),
                                         params.get("seed", 0)):
        g = gs.graph_from_mask(n, m)
        for v in range(n):
            a, b = g.copy(), g.copy()
            if not broken:
                a.local_complement(v)
            b.delete(v)
            rows.append(["RULE", str(n), str(m), str(v), dump(a, range(n)), dump(b, range(n))])
    return rows


def test_graph_rules_pass_on_correct_rules_and_fail_on_a_wrong_one(lean):
    params = {"max_vertices": 4, "random_graphs": 20}
    lean(graph_rule_rows(params))
    r = formal_graph_rules.run(None, params, CTX)
    assert r.outcome == "pass", r.summary
    assert r.evidence["cases"] == sum(n * 2 ** (n * (n - 1) // 2) for n in range(5)) + sum(
        n for n, _ in formal_graph_rules.cases(4, 20, 0)[sum(2 ** (n * (n - 1) // 2) for n in range(5)):])
    lean(graph_rule_rows(params, broken=True))
    assert formal_graph_rules.run(None, params, CTX).outcome == "fail"


# --------------------------------------------------------------------------- grid

def grid_rows(side, diagonal=False):
    rows = []
    for a in range(1, side + 1):
        for b in range(1, side + 1):
            es = sorted(tuple(sorted(e)) for e in gs.square_grid(a, b).edges())
            if diagonal and a > 1 and b > 1:
                es.append((0, b + 1))
            rows.append(["GRID", str(a), str(b), ";".join(f"{x}-{y}" for x, y in es)])
    return rows


def test_grid(lean):
    lean(grid_rows(4))
    assert formal_grid.run(None, {"max_side": 4}, CTX).outcome == "pass"
    lean(grid_rows(4, diagonal=True))
    assert formal_grid.run(None, {"max_side": 4}, CTX).outcome == "fail"


# --------------------------------------------------------------------------- Realizes

def realizes_rows(params, ignore_alive=False):
    r = random.Random(params.get("seed", 0))
    cases = [formal_realizes.make_case(k, r) for k in formal_realizes.KINDS for _ in range(params["cases_per_kind"])]
    out = []
    for k, (alive, edges, n, target, outs) in enumerate(cases):
        v = formal_realizes.expected(outs[:n] if ignore_alive else alive, edges, n, target, outs)
        out.append(["REAL", str(k), "true" if v else "false"])
    return out


def test_realizes(lean):
    params = {"cases_per_kind": 25}
    lean(realizes_rows(params))
    r = formal_realizes.run(None, params, CTX)
    assert r.outcome == "pass", r.summary
    assert r.evidence["by_kind"]["holds"]["true"] == 25 and r.evidence["by_kind"]["extra_alive"]["true"] == 0
    lean(realizes_rows(params, ignore_alive=True))
    assert formal_realizes.run(None, params, CTX).outcome == "fail"


# --------------------------------------------------------------------------- lattice and coordinates

def lattice_rows(radius, extra_bond=False, bad_pt=False):
    W = fe.window(radius)
    rows = []
    for p in W:
        x, y = lean_pt(p)
        if bad_pt:
            y = 3 * p[1]
        rows.append(["SITE", *map(str, p), str(lean_name(p)), str(x), str(y)])
    for p in W:
        for q in W:
            wrong = extra_bond and {p, q} == {(0, 0, 0), (1, 1, 1)}      # not a honeycomb bond
            if lean_hex_adj(p, q) or wrong:
                rows.append(["ADJ", *map(str, p), *map(str, q)])
    return rows


def test_lattice(lean):
    lean(lattice_rows(3))
    r = formal_lattice.run(None, {"radius": 3}, CTX)
    assert r.outcome == "pass", r.summary
    lean(lattice_rows(3, extra_bond=True))
    assert formal_lattice.run(None, {"radius": 3}, CTX).outcome == "fail"


def test_coordinates(lean):
    lean(lattice_rows(4))
    r = formal_coordinates.run(None, {"radius": 4, "patches": 60}, CTX)
    assert r.outcome == "pass", r.summary
    lean(lattice_rows(4, bad_pt=True))
    assert formal_coordinates.run(None, {"radius": 4, "patches": 60}, CTX).outcome == "fail"


# --------------------------------------------------------------------------- patch runs

def patch_run_rows(params, measure_keeps_edges=False):
    rows = []
    for k, (patch, ops) in enumerate(formal_patch_runs.make_cases(params["runs"], params.get("seed", 0))):
        for p in patch:
            rows.append(["NAME", str(k), *map(str, p), str(lean_name(p))])
        g = run_ops(lean_source(patch), ops, measure_keeps_edges)
        rows.append(["RUN", str(k), "none" if g is None else dump(g, [lean_name(p) for p in patch])])
    return rows


def test_patch_runs(lean):
    params = {"runs": 150}
    lean(patch_run_rows(params))
    r = formal_patch_runs.run(None, params, CTX)
    assert r.outcome == "pass", r.summary
    assert r.evidence["completed"] and r.evidence["refused"]
    lean(patch_run_rows(params, measure_keeps_edges=True))
    assert formal_patch_runs.run(None, params, CTX).outcome == "fail"


# --------------------------------------------------------------------------- the OP1 protocol

def protocol_rows(side, run_max, drop_last_op=False, extra_site=False):
    rows = []
    for a, b in itertools.product(range(1, side + 1), repeat=2):
        cands = [(i, j, s) for i in range(-2, 2 * a + 1) for j in range(-a - 1, b + 2) for s in (0, 1)]
        sites = [p for p in cands if in_patch(a, b, p)]
        if extra_site:
            sites.append((2 * a, b + 1, 0))
        rows.append(["PCARD", str(a), str(b), str(len(sites)), str(len(sites))])
        rows += [["PSITE", str(a), str(b), *map(str, p), str(lean_name(p))] for p in sites]
        ops = [op for r in range(a) for c in range(b) for op in gad_ops(r, c)]
        if drop_last_op:
            ops = ops[:-1]
        rows += [["POP", str(a), str(b), str(k), kind, *map(str, p), str(lean_name(p))] for k, (kind, p) in
                 enumerate(ops)]
        outs = [(2 * (k // b), k % b - k // b, 1) for k in range(a * b)]
        rows += [["POUT", str(a), str(b), str(k), *map(str, p), str(lean_name(p))] for k, p in enumerate(outs)]
        if a * b <= run_max:
            g = run_ops(lean_source(sites), ops)
            names = [lean_name(p) for p in sites]
            rows.append(["PRUN", str(a), str(b), dump(g, names), "true"])
            if a * b <= formal_protocol.DIRECT_MAX:
                rows.append(["PDIRECT", str(a), str(b), dump(g, names)])
    return rows


def test_the_op1_protocol_gives_the_cluster_state_in_the_simulation(lean):
    lean(protocol_rows(4, 6))
    r = formal_protocol.run(None, {"max_side": 4, "lean_run_max": 6}, CTX)
    assert r.outcome == "pass", (r.summary, r.evidence["failures"])
    assert all(row["sites"] == 4 * row["a"] * row["b"] for row in r.evidence["sizes"])


@pytest.mark.parametrize("breakage, words", [({"drop_last_op": True}, "not the a × b grid"),
                                             ({"extra_site": True}, "not 4ab")])
def test_the_op1_check_fails_on_a_broken_protocol(lean, breakage, words):
    lean(protocol_rows(3, 4, **breakage))
    r = formal_protocol.run(None, {"max_side": 3, "lean_run_max": 4}, CTX)
    assert r.outcome == "fail" and words in r.summary + str(r.evidence["failures"])
