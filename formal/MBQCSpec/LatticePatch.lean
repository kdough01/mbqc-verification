import MBQCSpec.GraphState
import Mathlib.Analysis.Convex.Hull
import Mathlib.Basic.Real.Basic
import Mathlib.Logic.Encodable.Basic

/-!
# Convex patches of the hexagonal (honeycomb) lattice graph state

A finite, hole-free convex patch of the 2D hexagonal (honeycomb) lattice graph state, converted into a target graph by
free local complementations and Pauli-Z measurements (which generate all single-qubit Pauli-X, Y, Z measurements).
Model and area-cost convention: Van den Nest, Miyake, Dür, Briegel, PRL 97, 150504 (2006); Van den Nest, Dür, Miyake,
Briegel, New J. Phys. 9, 204 (2007), Sec. 7, p. 32.
-/

namespace GraphState

/-- A bipartite lattice site label `(i, j, s)` with integer cell coordinates `(i, j)` and sublattice `s ∈ {0, 1}`. -/
abbrev Site := ℤ × ℤ × Fin 2

/-- A 2D crystal lattice: valid site predicate (`site`) and nearest-neighbour adjacency (`adj`). -/
structure Lattice where
  site : Site → Bool
  adj : Site → Site → Bool

/-- Honeycomb bond from an `s = 1` site `(i, j, 1)` to its three `s = 0` neighbours `(i, j, 0)`, `(i + 1, j, 0)`,
and `(i, j + 1, 0)` (standard brick-wall / skew-basis embedding of the degree-3 hexagonal lattice). -/
def hexUp (p q : Site) : Bool :=
  decide (p.2.2 = 1 ∧ q.2.2 = 0 ∧ (q.1 - p.1, q.2.1 - p.2.1) ∈ [((0 : ℤ), (0 : ℤ)), (1, 0), (0, 1)])

/-- Hexagonal (honeycomb) lattice: every `(i, j, s)` with `s ∈ {0, 1}` is a valid degree-3 lattice site. -/
def hexagonal : Lattice where
  site _ := true
  adj p q := hexUp p q || hexUp q p

/-- Encoding of a lattice site as a natural-number qubit ID (`Encodable.encode`). Only injectivity matters. -/
def name (p : Site) : ℕ := Encodable.encode p

theorem name_injective : Function.Injective name := Encodable.encode_injective

/-- Initial graph state on patch `P`: the induced subgraph of lattice `L` on `P` (sites outside `P` Z-deleted). -/
def source (L : Lattice) (P : Finset Site) : Graph :=
  ⟨P.image name, fun x y => decide (∃ p ∈ P, ∃ q ∈ P, name p = x ∧ name q = y ∧ L.adj p q)⟩

/-! ## Hole-free convex patches (`ConvexPatch`)

In the skew integer basis `(3i + s, 3j + s)`—an invertible affine image of the true Euclidean honeycomb embedding
(since convex hulls commute with affine transformations)—`ConvexPatch L P` requires every lattice site lying inside
the ℝ² convex hull of `P` to be included in `P`. Internal Z-deleted sites therefore count toward `P.card`. -/

/-- Integer plane coordinates of a site `(3i + s, 3j + s)`. -/
def pt (p : Site) : ℤ × ℤ := (3 * p.1 + (p.2.2 : ℕ), 3 * p.2.1 + (p.2.2 : ℕ))

/-- Embedding of `pt p` into `ℝ × ℝ` for Mathlib's `convexHull ℝ`. -/
def point (p : Site) : ℝ × ℝ := ((pt p).1, (pt p).2)

/-- `P` is a convex, hole-free patch of `L`: every lattice site inside `convexHull ℝ` of `P` belongs to `P`. -/
def ConvexPatch (L : Lattice) (P : Finset Site) : Prop :=
  ∀ q, L.site q = true → point q ∈ convexHull ℝ (point '' (P : Set Site)) → q ∈ P

/-! ## Conversion protocols (`PatchProtocol`) -/

/-- Allowed local operations on the patch: local complementation (`lc`) and Pauli-Z vertex measurement (`measureZ`). -/
inductive POp
  | lc (p : Site)
  | measureZ (p : Site)

/-- Single protocol step; returns `none` if the targeted site is absent or already measured. -/
def POp.step : POp → Graph → Option Graph
  | .lc p, G => if name p ∈ G.alive then some (GraphState.lc (name p) G) else none
  | .measureZ p, G => if name p ∈ G.alive then some (remove (name p) G) else none

/-- A conversion protocol: finite initial patch `patch` and ordered sequence of operations `ops`. -/
structure PatchProtocol where
  patch : Finset Site
  ops : List POp

/-- Result of executing `P.ops` sequentially on `source L P.patch`, or `none` if any step is invalid. -/
def PatchProtocol.run (L : Lattice) (P : PatchProtocol) : Option Graph :=
  P.ops.foldlM (fun G op => op.step G) (source L P.patch)

/-- Exact correctness predicate: all patch sites belong to `L`, every operation in `P.ops` succeeds on a live site,
all non-output sites are measured out, and the unmeasured output sites realize target graph `T` on `n` vertices. -/
def PatchProtocol.Produces (P : PatchProtocol) (L : Lattice) (n : ℕ) (T : ℕ → ℕ → Bool) (out : ℕ → Site) :
    Prop :=
  (∀ p ∈ P.patch, L.site p = true) ∧ ∃ G, P.run L = some G ∧ Realizes G n T (name ∘ out)

end GraphState
