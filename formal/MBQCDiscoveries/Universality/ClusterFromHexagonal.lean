import MBQCSpec.LatticePatch
import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexPatch
import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexGraph
import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexFinal

/-!
# The a × b square cluster state from a convex patch of the hexagonal lattice

Patch and gadgets: `Sol/HexPatch.lean`. The sweep invariant: `Sol/HexSweep.lean` (state before each gadget),
`Sol/HexStep.lean` (one gadget), `Sol/HexChain.lean` (all gadgets), `Sol/HexFinal.lean` (the final graph).
-/

namespace GraphState.ClusterFromHexagonal

/-- Claimed number of sites of the patch for the `a × b` cluster state. -/
def cost (a b : ℕ) : ℕ := 4 * a * b

/-- The protocol for the `a × b` cluster state. -/
def protocol (a b : ℕ) : PatchProtocol := ⟨HexPatch.patch a b, HexPatch.allOps a b⟩

/-- The site holding each vertex `r * b + c` of the target. -/
def out (a b : ℕ) : ℕ → Site := fun k => HexPatch.go (k / b) (k % b)

/-- The patch is convex: it contains every lattice site in its convex hull. -/
theorem convex (a b : ℕ) : ConvexPatch hexagonal (protocol a b).patch := HexPatch.patch_convex a b

/-- The patch has at most `cost a b` sites. -/
theorem size (a b : ℕ) : (protocol a b).patch.card ≤ cost a b := HexPatch.patch_card a b

/-- The protocol is valid and leaves exactly the `a × b` square-lattice cluster state. -/
theorem correctness (a b : ℕ) : (protocol a b).Produces hexagonal (a * b) (grid a b) (out a b) := by
  refine ⟨fun _ _ => rfl, _, ?_, HexSweep.realizes_final a b⟩
  show (HexPatch.allOps a b).foldlM (fun G op => op.step G) (source hexagonal (HexPatch.patch a b)) = _
  rw [HexSweep.start]
  exact HexSweep.all_run a b a le_rfl

end GraphState.ClusterFromHexagonal
