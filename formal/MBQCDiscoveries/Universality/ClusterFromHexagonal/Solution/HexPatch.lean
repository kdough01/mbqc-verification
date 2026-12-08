import MBQCSpec.LatticePatch
import Mathlib.Analysis.Convex.Combination
import Mathlib.Tactic

/-!
# The 4ab patch of the hexagonal lattice: definitions, convexity and size

Gadget `(r, c)` (`r < a`, `c < b`) consists of four sites: `gy r c = (2r-1, c-r, 1)` (Y measured),
`gv r c = (2r-1, c-r+1, 0)` and `gu r c = (2r, c-r, 0)` (X measurement of `gv` with neighbour `gu`, then Z of `gu`),
and the output `go r c = (2r, c-r, 1)`. The patch is the set of these sites; it is also the set of lattice sites
with `-3 ≤ 3i + s ≤ 6a - 5` and `0 ≤ i + 2j + s ≤ 2b - 1`.
-/

namespace GraphState.HexPatch

open GraphState

def Sat (H : List (ℤ × ℤ × ℤ)) (x : ℤ × ℤ) : Prop := ∀ h ∈ H, h.1 * x.1 + h.2.1 * x.2 ≤ h.2.2

instance (H : List (ℤ × ℤ × ℤ)) (x : ℤ × ℤ) : Decidable (Sat H x) := by unfold Sat; infer_instance

/-- Auxiliary convex-hull lemma for rational lattice combinations. -/
theorem convex_of_halfplanes (L : Lattice) (P : Finset Site) (H : List (ℤ × ℤ × ℤ))
    (hP : ∀ p ∈ P, Sat H (pt p)) (hQ : ∀ q, L.site q = true → Sat H (pt q) → q ∈ P) : ConvexPatch L P := by
  intro q hq hmem
  apply hQ q hq
  let K : Set (ℝ × ℝ) := {x | ∀ h ∈ H, (h.1 : ℝ) * x.1 + h.2.1 * x.2 ≤ h.2.2}
  have hK : Convex ℝ K := by
    intro x hx y hy a b ha hb hab h hh
    have h1 := hx h hh
    have h2 := hy h hh
    simp only [Prod.fst_add, Prod.snd_add, Prod.smul_fst, Prod.smul_snd, smul_eq_mul]
    have e := add_le_add (mul_le_mul_of_nonneg_left h1 ha) (mul_le_mul_of_nonneg_left h2 hb)
    calc (h.1 : ℝ) * (a * x.1 + b * y.1) + h.2.1 * (a * x.2 + b * y.2)
        = a * (h.1 * x.1 + h.2.1 * x.2) + b * (h.1 * y.1 + h.2.1 * y.2) := by ring
      _ ≤ a * h.2.2 + b * h.2.2 := e
      _ = h.2.2 := by rw [← add_mul, hab, one_mul]
  have hsub : point '' (P : Set Site) ⊆ K := by
    rintro _ ⟨p, hp, rfl⟩ h hh
    have := hP p hp h hh
    simp only [point]
    exact_mod_cast this
  intro h hh
  have := convexHull_min hsub hK hmem h hh
  simp only [point] at this
  exact_mod_cast this

/-- The defining inequalities of the patch. -/
def InPatch (a b : ℕ) (p : Site) : Prop :=
  -3 ≤ 3 * p.1 + ((p.2.2 : ℕ) : ℤ) ∧ 3 * p.1 + ((p.2.2 : ℕ) : ℤ) ≤ 6 * (a : ℤ) - 5 ∧
    0 ≤ p.1 + 2 * p.2.1 + ((p.2.2 : ℕ) : ℤ) ∧ p.1 + 2 * p.2.1 + ((p.2.2 : ℕ) : ℤ) ≤ 2 * (b : ℤ) - 1

instance (a b : ℕ) (p : Site) : Decidable (InPatch a b p) := by unfold InPatch; infer_instance

/-- A box containing the patch. -/
def box (a b : ℕ) : Finset Site :=
  Finset.Icc (-1 : ℤ) (2 * a - 2) ×ˢ Finset.Icc (-(a : ℤ)) b ×ˢ (Finset.univ : Finset (Fin 2))

def patch (a b : ℕ) : Finset Site := (box a b).filter (InPatch a b)

theorem mem_patch (a b : ℕ) (p : Site) : p ∈ patch a b ↔ InPatch a b p := by
  obtain ⟨i, j, s⟩ := p
  simp only [patch, box, Finset.mem_filter, Finset.mem_product, Finset.mem_Icc, Finset.mem_univ, and_true,
    InPatch]
  have hs := s.isLt
  constructor
  · intro h; exact h.2
  · intro h; refine ⟨⟨⟨?_, ?_⟩, ?_, ?_⟩, h⟩ <;> omega

theorem patch_convex (a b : ℕ) : ConvexPatch hexagonal (patch a b) := by
  apply convex_of_halfplanes _ _ [(-1, 0, 3), (1, 0, 6 * a - 5), (-1, -2, 0), (1, 2, 6 * b - 3)]
  · rintro ⟨i, j, s⟩ hp
    rw [mem_patch] at hp
    simp only [InPatch] at hp
    simp only [Sat, pt, List.mem_cons, List.not_mem_nil, forall_eq_or_imp, or_false, forall_eq]
    refine ⟨?_, ?_, ?_, ?_⟩ <;> omega
  · rintro ⟨i, j, s⟩ _ h
    simp only [Sat, pt, List.mem_cons, List.not_mem_nil, forall_eq_or_imp, or_false, forall_eq] at h
    rw [mem_patch]
    simp only [InPatch]
    refine ⟨?_, ?_, ?_, ?_⟩ <;> omega

theorem patch_card (a b : ℕ) : (patch a b).card ≤ 4 * a * b := by
  let T : Finset Site := Finset.Icc (-1 : ℤ) (2 * a - 2) ×ˢ Finset.Ico (0 : ℤ) b ×ˢ Finset.univ
  have hT : T.card = 4 * a * b := by
    simp only [T, Finset.card_product, Int.card_Icc, Int.card_Ico, Finset.card_univ, Fintype.card_fin]
    have h1 : (2 * (a : ℤ) - 2 + 1 - -1).toNat = 2 * a := by omega
    have h2 : ((b : ℤ) - 0).toNat = b := by omega
    rw [h1, h2]; ring
  rw [← hT]
  apply Finset.card_le_card_of_injOn (fun p => (p.1, p.2.1 + (p.1 + ((p.2.2 : ℕ) : ℤ)) / 2, p.2.2))
  · rintro ⟨i, j, s⟩ hp
    rw [Finset.mem_coe, mem_patch] at hp
    simp only [InPatch] at hp
    have hs := s.isLt
    simp only [T, Finset.coe_product, Set.mem_prod, Finset.coe_Icc, Set.mem_Icc, Finset.coe_Ico, Set.mem_Ico,
      Finset.coe_univ, Set.mem_univ, and_true]
    omega
  · rintro ⟨i, j, s⟩ _ ⟨i', j', s'⟩ _ h
    simp only [Prod.mk.injEq] at h
    obtain ⟨rfl, h2, rfl⟩ := h
    have : j = j' := by omega
    rw [this]

/-! ## Gadget sites -/

def sY (r c : ℤ) : Site := (2 * r - 1, c - r, 1)
def sV (r c : ℤ) : Site := (2 * r - 1, c - r + 1, 0)
def sU (r c : ℤ) : Site := (2 * r, c - r, 0)
def sO (r c : ℤ) : Site := (2 * r, c - r, 1)

def gy (r c : ℕ) : Site := sY r c
def gv (r c : ℕ) : Site := sV r c
def gu (r c : ℕ) : Site := sU r c
def go (r c : ℕ) : Site := sO r c

/-- The operations of gadget `(r, c)`: Y measurement of `gy`, X measurement of `gv` with neighbour `gu`, Z
measurement of `gu`. -/
def gadOps (r c : ℕ) : List POp :=
  [.lc (gy r c), .measureZ (gy r c), .lc (gu r c), .lc (gv r c), .lc (gu r c), .measureZ (gv r c),
    .measureZ (gu r c)]

/-- All gadgets, row `r` major, column `c` increasing. -/
def allOps (a b : ℕ) : List POp := (List.range a).flatMap fun r => (List.range b).flatMap fun c => gadOps r c

theorem gy_mem {a b r c : ℕ} (hr : r < a) (hc : c < b) : gy r c ∈ patch a b := by
  rw [mem_patch]; simp only [InPatch, gy, sY]; omega
theorem gv_mem {a b r c : ℕ} (hr : r < a) (hc : c < b) : gv r c ∈ patch a b := by
  rw [mem_patch]; simp only [InPatch, gv, sV]; omega
theorem gu_mem {a b r c : ℕ} (hr : r < a) (hc : c < b) : gu r c ∈ patch a b := by
  rw [mem_patch]; simp only [InPatch, gu, sU]; omega
theorem go_mem {a b r c : ℕ} (hr : r < a) (hc : c < b) : go r c ∈ patch a b := by
  rw [mem_patch]; simp only [InPatch, go, sO]; omega

end GraphState.HexPatch
