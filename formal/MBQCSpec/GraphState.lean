import Mathlib.Data.Finset.Image

/-!
# Graph states up to Pauli corrections: core graph rules and target cluster grid

Minimal core specification of stabilizer graph-state transformations up to outcome-dependent Pauli corrections,
extracted from `formal-mbqc` for auditing the OP1 Hexagonal Lattice Universality theorem (`ClusterFromHexagonal`):

* A state is recorded by its simple graph `G`: the physical quantum state is the stabilizer graph state `|G⟩` up to
  single-qubit Pauli corrections determined by prior measurement outcomes.
* The local Clifford `exp(-iπ/4 X_v) ∏_{w ∈ N(v)} exp(iπ/4 Z_w)` (cost 0) maps `G` to its local complement `lc v G`
  (Van den Nest, Dehaene, De Moor, Phys. Rev. A 69, 022316 (2004)).
* A Pauli-Z measurement of `v` removes `v` and its incident edges (`remove v G`; Hein, Eisert, Briegel, Phys. Rev. A
  69, 062311 (2004)). Single-qubit Pauli-X and Pauli-Y measurements are realized as Pauli-Z measurements preceded by
  free local complementations (`Y(v) = lc(v) → Z(v)`; `X(v) = lc(u) → lc(v) → lc(u) → Z(v)` for a neighbor `u`), so
  they require no separate primitive rule.

Cross-checked exhaustively against an Aaronson-Gottesman stabilizer-tableau simulator on all graphs up to 6 vertices
and randomized graphs on 7–9 vertices (`scripts/checkers/graph_rules_check.py`).
-/

namespace GraphState

/-- A graph on qubits named by natural numbers: the qubits still present (`alive`), and adjacency (`adj`). -/
structure Graph where
  alive : Finset ℕ
  adj : ℕ → ℕ → Bool

/-- Local complementation at `v`: toggles every edge between two distinct neighbours of `v`. -/
def lc (v : ℕ) (G : Graph) : Graph :=
  ⟨G.alive, fun x y => xor (G.adj x y) (x != y && G.adj v x && G.adj v y)⟩

/-- Removal of `v` (a Pauli-Z measurement). -/
def remove (v : ℕ) (G : Graph) : Graph :=
  ⟨G.alive.erase v, fun x y => G.adj x y && x != v && y != v⟩

/-- `G` holds the target graph `T` on vertices `0, …, n - 1`, with logical vertex `i` located at qubit `out i`:
the output labels are distinct, `G.alive` consists of `out 0, …, out (n - 1)` (all other sites measured out),
and the adjacency on `G` matches `T` identically. -/
def Realizes (G : Graph) (n : ℕ) (T : ℕ → ℕ → Bool) (out : ℕ → ℕ) : Prop :=
  (∀ i < n, ∀ j < n, out i = out j → i = j) ∧ G.alive = (Finset.range n).image out ∧
    ∀ i < n, ∀ j < n, G.adj (out i) (out j) = T i j

/-- Target `a × b` 2D square-lattice cluster state (`_rows = a`, `cols = b`), with vertex `(r, c)` indexed as
`r * cols + c` (`0 ≤ r < a`, `0 ≤ c < b`) and nearest-neighbour horizontal and vertical grid edges. -/
def grid (_rows cols : ℕ) (i j : ℕ) : Bool :=
  (i / cols == j / cols && (i % cols + 1 == j % cols || j % cols + 1 == i % cols)) ||
  (i % cols == j % cols && (i / cols + 1 == j / cols || j / cols + 1 == i / cols))

end GraphState
