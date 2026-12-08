import MBQCSpec.LatticePatch

/-!
# Square Cluster State from Hexagonal Lattice Patch Specification

Parameterized specification for converting a hole-free convex patch (`ConvexPatch`) of the hexagonal (honeycomb)
lattice graph state (`MBQCSpec/LatticePatch.lean`) into the `a × b` square-lattice cluster state (`grid a b`) under
local complementations and Pauli-Z measurements (with X and Y measurements realized via local complementations),
bounding total patch size `cost a b` (including Z-deleted sites).

Published baseline: `16` sites per cluster qubit in the bulk (Van den Nest, Dür, Miyake, Briegel, New J. Phys. 9, 204
(2007), Sec. 7, p. 32), with a refined baseline of `6` sites per qubit via Pauli-X path contraction (Wei, Affleck,
Raussendorf, Phys. Rev. A 86, 032328 (2012), Sec. V.A). The degenerate cases `a = 0` or `b = 0` are realized by the
empty patch.
-/

namespace GraphState.ClusterFromHexagonal

/-- Claimed number of sites of the patch for the `a × b` cluster state. -/
def cost (a b : ℕ) : ℕ := sorry

/-- The protocol for the `a × b` cluster state. -/
def protocol (a b : ℕ) : PatchProtocol := sorry

/-- The site holding each vertex `r * b + c` of the target. -/
def out (a b : ℕ) : ℕ → Site := sorry

/-- The patch is convex: it contains every lattice site in its convex hull. -/
theorem convex (a b : ℕ) : ConvexPatch hexagonal (protocol a b).patch := by sorry

/-- The patch has at most `cost a b` sites. -/
theorem size (a b : ℕ) : (protocol a b).patch.card ≤ cost a b := by sorry

/-- The protocol is valid and leaves exactly the `a × b` square-lattice cluster state. -/
theorem correctness (a b : ℕ) : (protocol a b).Produces hexagonal (a * b) (grid a b) (out a b) := by sorry

end GraphState.ClusterFromHexagonal
