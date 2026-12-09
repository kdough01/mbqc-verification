"""
vdn2007.py — the published hexagonal-to-cluster construction, rebuilt from the paper.

Van den Nest, Dür, Miyake, Briegel, "Fundamentals of universality in one-way quantum computation", New J. Phys. 9,
204 (2007) (arXiv:quant-ph/0702116v2), Sec. 7, Theorem 11 and Fig. 2; the same figure is Fig. 1 of Van den Nest,
Miyake, Dür, Briegel, PRL 97, 150504 (2006). The text gives the first two steps; the third is given only in the
figure:

  (a) -> (b)  sigma_y on every vertex of one sublattice of the honeycomb: the other sublattice becomes the
              triangular lattice (local complementation joins the three neighbours of each measured vertex).
  (b) -> (c)  sigma_z on the vertices marked with diamonds, every second vertex of every second row: the kagome
              lattice.
  (c) -> (d)  sigma_y on the red squares (1), then sigma_y on the green squares (2), then sigma_z on the cyan
              diamonds (3); the unmarked kagome vertices are left in the 2D cluster state.

Coordinates. Triangular-lattice vertex (k, r): row r from the top of panel (c), position k in units of half the
lattice spacing, so vertices have k + r odd and neighbours are (k±2, r), (k±1, r±1). FIGURE_2C lists every marker
of panel (c), read from the arXiv PDF rendered at 1200 dpi (markers found by colour, each mapped to the lattice;
the "(c)" label hides the first vertices of rows 0 and 1, and the legend "3 1 2" is not a marker). `role` is the
same pattern as a rule, periodic with the output lattice U1 = (5, -3), U2 = (7, -1); tests/test_vdn2007.py checks
that the rule reproduces every marker and every unmarked vertex of the figure.

A triangular vertex (k, r) is the honeycomb site (i, j, 0) with k = i - j + 1, r = i + j (formal/MBQCSpec's site
convention), and the sigma_y-measured sublattice of step (a) is s = 1. Each output's cell holds 8 triangular
vertices (det(U1, U2) = 16 half-units, half of them vertices), so 16 honeycomb sites: the paper's "eight hexagons"
per unit square.
"""

from __future__ import annotations

from checks._shared.graph_states import Graph, euclid, honeycomb_neighbours

# panel (c): row -> {k: marker}; 1 red square (sigma_y, first), 2 green square (sigma_y, second), 3 cyan diamond
# (sigma_z, third)
FIGURE_2C = {
    0: {5: 2, 13: 2, 17: 3},
    1: {4: 1, 6: 2, 8: 1, 10: 3, 12: 1, 14: 2, 16: 1},
    2: {3: 3, 7: 2, 15: 2},
    3: {0: 2, 2: 1, 6: 1, 8: 2, 10: 1, 12: 3, 14: 1, 16: 2, 18: 1},
    4: {1: 2, 5: 3, 9: 2, 17: 2},
    5: {0: 1, 2: 2, 4: 1, 8: 1, 10: 2, 12: 1, 14: 3, 16: 1, 18: 2},
    6: {3: 2, 7: 3, 11: 2},
    7: {0: 3, 2: 1, 4: 2, 6: 1, 10: 1, 12: 2, 14: 1, 16: 3, 18: 1},
    8: {5: 2, 9: 3, 13: 2},
    9: {0: 1, 2: 3, 4: 1, 6: 2, 8: 1, 12: 1, 14: 2, 16: 1, 18: 3},
}
FIGURE_WINDOW = (range(0, 19), range(0, 10))          # k, r of panel (c)
FIGURE_HIDDEN = {(0, 1), (1, 0), (2, 1)}              # behind the "(c)" label
U1, U2 = (5, -3), (7, -1)                             # the output lattice, in (k, r)
ROLE_NAME = {1: "red", 2: "green", 3: "cyan"}
_KEYS = {"red": {(9, 5), (13, 9), (1, 13), (5, 1)}, "green": {(11, 15), (3, 7)}, "cyan": {(15, 3)}, "out": {(7, 11)}}


def role(k: int, r: int) -> str:
    """What happens to triangular vertex (k, r): 'b' (sigma_z in step (b)), 'red', 'green', 'cyan' or 'out'."""
    if (k + r) % 2 != 1:
        raise ValueError(f"({k}, {r}) is not a triangular-lattice vertex")
    if r % 2 == 0 and (k + r) % 4 == 3:
        return "b"
    key = ((-k - 7 * r) % 16, (3 * k + 5 * r) % 16)     # 16 x (coordinates in the basis U1, U2) mod 16
    for name, keys in _KEYS.items():
        if key in keys:
            return name
    raise ValueError(f"({k}, {r}) has no role")       # cannot happen for a vertex


def kr(i: int, j: int) -> tuple[int, int]:
    return (i - j + 1, i + j)


def ij(k: int, r: int) -> tuple[int, int]:
    return ((k - 1 + r) // 2, (r - k + 1) // 2)


ANCHOR = (4, 3)                                       # an output vertex of panel (c)


def patch(a: int, b: int, margin: float = 0.0):
    """(honeycomb sites, {(m, n): output site}) for the a x b cluster state: every site whose position lies in the
    parallelogram made of the outputs' a x b cells (widened by `margin` cells), output (m, n) at
    ANCHOR + m U1 + n U2."""
    i0, j0 = ij(*ANCHOR)
    du1, du2 = ij(ANCHOR[0] + U1[0], ANCHOR[1] + U1[1]), ij(ANCHOR[0] + U2[0], ANCHOR[1] + U2[1])
    e1 = [euclid(*du1, 0)[t] - euclid(i0, j0, 0)[t] for t in (0, 1)]
    e2 = [euclid(*du2, 0)[t] - euclid(i0, j0, 0)[t] for t in (0, 1)]
    det = e1[0] * e2[1] - e1[1] * e2[0]
    o = euclid(i0, j0, 0)
    lo, eps = -0.5 - margin - 1e-9, 1e-9

    def inside(p) -> bool:
        x, y = euclid(*p)
        dx, dy = x - o[0], y - o[1]
        u, v = (dx * e2[1] - dy * e2[0]) / det, (e1[0] * dy - e1[1] * dx) / det
        return lo <= u <= a - 0.5 + margin + eps and lo <= v <= b - 0.5 + margin + eps

    reach = 4 * (a + b) + 12
    sites = [(i, j, s) for i in range(i0 - reach, i0 + reach) for j in range(j0 - reach, j0 + reach) for s in (0, 1)
             if inside((i, j, s))]
    d1, d2 = (du1[0] - i0, du1[1] - j0), (du2[0] - i0, du2[1] - j0)
    outs = {(m, n): (i0 + m * d1[0] + n * d2[0], j0 + m * d1[1] + n * d2[1], 0) for m in range(a) for n in range(b)}
    return sites, outs


def source_graph(sites) -> Graph:
    """The honeycomb's induced graph on `sites`, from its Euclidean bonds."""
    present = set(sites)
    return Graph(sites, [(p, q) for p in sites for q in honeycomb_neighbours(p) if q in present and p < q])


def operations(sites, outs, shuffle=None) -> list[tuple[str, tuple]]:
    """The published measurements, in order, as ('lc' | 'z', site); a Pauli-Y measurement is a local
    complementation then a Z measurement. Outputs outside the target are measured in Z at the end. `shuffle`
    (a random.Random) reorders the measurements within each step."""
    def ordered(xs):
        if shuffle is not None:
            shuffle.shuffle(xs)
        return xs
    tri = [p for p in sites if p[2] == 0]
    roles = {p: role(*kr(p[0], p[1])) for p in tri}
    ops: list[tuple[str, tuple]] = []
    for p in ordered([p for p in sites if p[2] == 1]):             # (a) sigma_y
        ops += [("lc", p), ("z", p)]
    for p in ordered([p for p in tri if roles[p] == "b"]):         # (b) sigma_z
        ops.append(("z", p))
    for name, y in (("red", True), ("green", True), ("cyan", False)):    # (c) 1, 2, 3
        for p in ordered([p for p in tri if roles[p] == name]):
            ops += [("lc", p), ("z", p)] if y else [("z", p)]
    keep = set(outs.values())
    for p in ordered([p for p in tri if roles[p] == "out" and p not in keep]):
        ops.append(("z", p))
    return ops


def target(outs) -> Graph:
    """The a x b square lattice on the output sites."""
    return Graph(list(outs.values()), [(outs[m, n], outs[q]) for (m, n) in outs for q in ((m + 1, n), (m, n + 1))
                                       if q in outs])
