"""
graph_states.py — graph states under local complementation and Pauli-Z measurement, tracked two ways: as a graph
(the textbook rules, written here from the literature) and as a quantum state in a Stim stabilizer simulation.

Used by the differential tests that compare the formal/ Lean definitions with physics (checks/differential/
formal_*.py). Nothing here comes from the Lean files or from the OP1 package's checkers.

Rules (Hein, Eisert, Briegel, PRA 69, 062311 (2004); Van den Nest, Dehaene, De Moor, PRA 69, 022316 (2004)):
  - |G> is the joint +1 eigenstate of K_v = X_v prod_{w in N(v)} Z_w; prepared as H on every qubit, then CZ on
    every edge.
  - Local complementation at v: exp(-i pi/4 X_v) prod_{w in N(v)} exp(+i pi/4 Z_w) |G> = |tau_v(G)>, where tau_v
    toggles every edge between two distinct neighbours of v. In Stim: SQRT_X on v, S_DAG on each neighbour (both
    are these rotations up to a global phase). The inverse (SQRT_X_DAG, S) gives the same graph state.
  - A Pauli-Z measurement of v leaves v in a Z eigenstate and the rest in |G - v>, up to Z corrections on the
    neighbours of v when the outcome is 1.

`matches` compares the simulated state with a graph state through n independent commuting stabilizer generators
(K_v for the qubits still present, Z_m for the measured ones). If each has expectation +-1, the state is that graph
state times the measured qubits' basis states, up to a Pauli operator; with `exact`, every expectation must be +1.
"""

from __future__ import annotations

import itertools
import math
import random
from collections.abc import Hashable, Iterable


class Graph:
    """A simple undirected graph on hashable vertex labels."""

    def __init__(self, vertices: Iterable[Hashable] = (), edges: Iterable[tuple] = ()):
        self.adj: dict = {v: set() for v in vertices}
        for a, b in edges:
            if a == b:
                raise ValueError(f"self-loop at {a!r}")
            self.adj[a].add(b)
            self.adj[b].add(a)

    def copy(self) -> "Graph":
        g = Graph()
        g.adj = {v: set(n) for v, n in self.adj.items()}
        return g

    @property
    def vertices(self) -> set:
        return set(self.adj)

    def edges(self) -> set[frozenset]:
        return {frozenset((a, b)) for a, ns in self.adj.items() for b in ns}

    def same_as(self, other: "Graph") -> bool:
        return self.vertices == other.vertices and self.edges() == other.edges()

    def local_complement(self, v) -> None:
        """Toggle every edge between two distinct neighbours of v."""
        for x, y in itertools.combinations(sorted(self.adj[v], key=repr), 2):
            if y in self.adj[x]:
                self.adj[x].discard(y)
                self.adj[y].discard(x)
            else:
                self.adj[x].add(y)
                self.adj[y].add(x)

    def delete(self, v) -> None:
        """Remove v and its edges (the graph after a Pauli-Z measurement of v)."""
        for w in self.adj.pop(v):
            self.adj[w].discard(v)


def graph_from_mask(n: int, mask: int) -> Graph:
    """Graph on 0..n-1 whose k-th pair (i < j, in lexicographic order) is an edge iff bit k of mask is set."""
    pairs = [(i, j) for i in range(n) for j in range(n) if i < j]
    return Graph(range(n), [p for k, p in enumerate(pairs) if mask >> k & 1])


def parse_dump(text: str) -> Graph:
    """The `alive|a-b;c-d` form the Lean exporters print."""
    alive_s, _, edges_s = text.partition("|")
    alive = [int(x) for x in alive_s.split(",") if x]
    edges = [tuple(int(x) for x in e.split("-")) for e in edges_s.split(";") if e]
    return Graph(alive, edges)


class Physical:
    """A stabilizer simulation of the graph state of `graph`, with the graph tracked alongside.

    lc(v) applies the local Clifford of a local complementation (neighbours taken from the tracked graph, which a
    real experiment also knows classically); measure_z(v) measures v (random outcome, or forced with `outcome`).
    """

    def __init__(self, graph: Graph, seed: int | None = None):
        import stim
        self.index = {v: i for i, v in enumerate(sorted(graph.adj, key=repr))}
        self.n = len(self.index)
        self.sim = stim.TableauSimulator(seed=seed)
        for q in range(self.n):
            self.sim.h(q)
        for e in graph.edges():
            a, b = tuple(e)
            self.sim.cz(self.index[a], self.index[b])
        self.graph = graph.copy()
        self.measured: dict = {}

    def lc(self, v) -> None:
        if v not in self.graph.adj:
            raise KeyError(f"local complementation at {v!r}, which is not present")
        self.sim.sqrt_x(self.index[v])
        for w in self.graph.adj[v]:
            self.sim.s_dag(self.index[w])
        self.graph.local_complement(v)

    def measure_z(self, v, outcome: bool | None = None) -> bool:
        if v not in self.graph.adj:
            raise KeyError(f"Z measurement of {v!r}, which is not present")
        q = self.index[v]
        if outcome is not None:
            self.sim.postselect_z(q, desired_value=outcome)
        m = bool(self.sim.measure(q))
        self.measured[v] = m
        self.graph.delete(v)
        return m

    def generators(self, graph: Graph):
        import stim
        for v in sorted(graph.adj, key=repr):
            p = stim.PauliString(self.n)
            p[self.index[v]] = "X"
            for w in graph.adj[v]:
                p[self.index[w]] = "Z"
            yield p
        for m in self.measured:
            p = stim.PauliString(self.n)
            p[self.index[m]] = "Z"
            yield p

    def matches(self, graph: Graph | None = None, exact: bool = False) -> bool:
        """Is the simulated state the graph state of `graph` (default: the tracked graph) on the qubits not yet
        measured, up to a Pauli operator (or exactly, with `exact`)?"""
        g = self.graph if graph is None else graph
        if set(g.adj) != set(self.index) - set(self.measured):
            return False
        want = {1} if exact else {1, -1}
        return all(self.sim.peek_observable_expectation(p) in want for p in self.generators(g))


# ------------------------------------------------------------------ the honeycomb, from its Euclidean geometry

SQRT3 = math.sqrt(3.0)
A1 = (1.0, 0.0)                    # lattice vectors of the triangular Bravais lattice, unit length, 60 degrees apart
A2 = (0.5, SQRT3 / 2)
BOND = 1 / SQRT3                   # nearest-neighbour distance of the honeycomb with these lattice vectors


def euclid(i: int, j: int, s: int) -> tuple[float, float]:
    """Position of site (i, j, s): sublattice 0 at i A1 + j A2, sublattice 1 shifted by (A1 + A2) / 3."""
    t = s / 3
    return ((i + t) * A1[0] + (j + t) * A2[0], (i + t) * A1[1] + (j + t) * A2[1])


def honeycomb_adjacent(p, q, tol: float = 1e-9) -> bool:
    """Nearest neighbours in the Euclidean embedding (distance equal to the bond length)."""
    (x1, y1), (x2, y2) = euclid(*p), euclid(*q)
    return abs(math.hypot(x1 - x2, y1 - y2) - BOND) < tol


def honeycomb_neighbours(p) -> list[tuple[int, int, int]]:
    """The sites at bond distance from p, found by searching the cells around it."""
    i, j, _ = p
    out = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for s in (0, 1):
                q = (i + di, j + dj, s)
                if q != p and honeycomb_adjacent(p, q):
                    out.append(q)
    return out


def convex_hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Andrew's monotone chain; collinear boundary points dropped."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 1e-12:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 1e-12:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def in_hull(hull: list[tuple[float, float]], q: tuple[float, float], tol: float = 1e-9) -> bool:
    """Is q inside or on the convex polygon `hull` (counter-clockwise)? Handles a degenerate hull (point, segment)."""
    if len(hull) == 1:
        return math.dist(hull[0], q) < tol
    if len(hull) == 2:
        (ax, ay), (bx, by) = hull
        cr = (bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax)
        dot = (q[0] - ax) * (bx - ax) + (q[1] - ay) * (by - ay)
        return abs(cr) < tol and -tol <= dot <= (bx - ax) ** 2 + (by - ay) ** 2 + tol
    for k in range(len(hull)):
        (ax, ay), (bx, by) = hull[k], hull[(k + 1) % len(hull)]
        if (bx - ax) * (q[1] - ay) - (by - ay) * (q[0] - ax) < -tol:
            return False
    return True


def sites_in_hull(sites: list[tuple[int, int, int]], margin: int = 2) -> set[tuple[int, int, int]]:
    """Every honeycomb site whose Euclidean position lies in the convex hull of `sites`."""
    hull = convex_hull([euclid(*p) for p in sites])
    i0, i1 = min(p[0] for p in sites) - margin, max(p[0] for p in sites) + margin
    j0, j1 = min(p[1] for p in sites) - margin, max(p[1] for p in sites) + margin
    return {(i, j, s) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1) for s in (0, 1)
            if in_hull(hull, euclid(i, j, s))}


def square_grid(a: int, b: int) -> Graph:
    """The a x b square lattice, vertex (r, c) numbered r * b + c."""
    edges = []
    for r in range(a):
        for c in range(b):
            if c + 1 < b:
                edges.append((r * b + c, r * b + c + 1))
            if r + 1 < a:
                edges.append((r * b + c, (r + 1) * b + c))
    return Graph(range(a * b), edges)


def rng(seed: int) -> random.Random:
    return random.Random(seed)
