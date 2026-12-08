import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexPatch
import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexGraph

namespace GraphState.HexSweep

open GraphState HexPatch HexGraph

/-- Gadget row of a site. -/
def gr (p : Site) : ℤ := (p.1 + 1) / 2
/-- Gadget column of a site. -/
def gc (p : Site) : ℤ := p.2.1 + (p.1 + 1) / 2 - (p.1 % 2 + 1 - ((p.2.2 : ℕ) : ℤ)) / 2

def IsOut (p : Site) : Prop := (p.2.2 : ℕ) = 1 ∧ p.1 % 2 = 0
instance (p : Site) : Decidable (IsOut p) := by unfold IsOut; infer_instance

/-- Gadget `(r, c)` comes before `(r0, c0)`. -/
def Done (r0 c0 r c : ℤ) : Prop := r < r0 ∨ (r = r0 ∧ c < c0)
instance (r0 c0 r c : ℤ) : Decidable (Done r0 c0 r c) := by unfold Done; infer_instance

def GAdj (p q : Site) : Prop :=
  (gr p = gr q ∧ (gc p = gc q + 1 ∨ gc q = gc p + 1)) ∨ (gc p = gc q ∧ (gr p = gr q + 1 ∨ gr q = gr p + 1))
instance (p q : Site) : Decidable (GAdj p q) := by unfold GAdj; infer_instance

/-- Sites alive before gadget `(r0, c0)`. -/
def alive (a b : ℕ) (r0 c0 : ℤ) : Finset Site :=
  (patch a b).filter fun p => IsOut p ∨ ¬ Done r0 c0 (gr p) (gc p)

/-- Edges before gadget `(r0, c0)`. -/
def E (r0 c0 : ℤ) (p q : Site) : Bool :=
  hexagonal.adj p q ||
  decide (IsOut p ∧ IsOut q ∧ Done r0 c0 (gr p) (gc p) ∧ Done r0 c0 (gr q) (gc q) ∧ GAdj p q) ||
  decide (p = sO r0 (c0 - 1) ∧ q = sY r0 c0) || decide (q = sO r0 (c0 - 1) ∧ p = sY r0 c0)

theorem site_eq (p q : Site) : p = q ↔ p.1 = q.1 ∧ p.2.1 = q.2.1 ∧ (p.2.2 : ℕ) = (q.2.2 : ℕ) := by
  obtain ⟨i, j, s⟩ := p; obtain ⟨i', j', s'⟩ := q
  simp only [Prod.mk.injEq, Fin.val_inj]

theorem hex_adj (p q : Site) : hexagonal.adj p q = decide (
    ((p.2.2 : ℕ) = 1 ∧ (q.2.2 : ℕ) = 0 ∧ ((q.1 = p.1 ∧ q.2.1 = p.2.1) ∨ (q.1 = p.1 + 1 ∧ q.2.1 = p.2.1) ∨
      (q.1 = p.1 ∧ q.2.1 = p.2.1 + 1))) ∨
    ((q.2.2 : ℕ) = 1 ∧ (p.2.2 : ℕ) = 0 ∧ ((p.1 = q.1 ∧ p.2.1 = q.2.1) ∨ (p.1 = q.1 + 1 ∧ p.2.1 = q.2.1) ∨
      (p.1 = q.1 ∧ p.2.1 = q.2.1 + 1)))) := by
  obtain ⟨i, j, s⟩ := p; obtain ⟨i', j', s'⟩ := q
  simp only [hexagonal, hexUp, Bool.decide_or, List.mem_cons, Prod.mk.injEq, List.not_mem_nil, or_false]
  rw [Bool.eq_iff_iff]
  simp only [Bool.or_eq_true, decide_eq_true_eq, Fin.ext_iff, Fin.val_one, Fin.val_zero]
  have hs := s.isLt; have hs' := s'.isLt
  omega


theorem mem_alive_iff {a b : ℕ} {r0 c0 : ℤ} (p : Site) :
    p ∈ alive a b r0 c0 ↔ InPatch a b p ∧ (IsOut p ∨ ¬ Done r0 c0 (gr p) (gc p)) := by
  simp only [alive, Finset.mem_filter, mem_patch]

theorem E_true_of (r0 c0 : ℤ) (x z : Site) (h : hexagonal.adj x z = true) : E r0 c0 x z = true := by
  simp only [E, h, Bool.true_or]

theorem E_false_of (r0 c0 : ℤ) (x z : Site) (h : hexagonal.adj x z = false) (h1 : ¬ IsOut x)
    (h2 : ¬ (x = sO r0 (c0 - 1) ∧ z = sY r0 c0)) (h3 : ¬ (z = sO r0 (c0 - 1) ∧ x = sY r0 c0)) :
    E r0 c0 x z = false := by
  simp only [E, h, Bool.false_or, Bool.or_eq_false_iff, decide_eq_false_iff_not]
  exact ⟨⟨fun h' => h1 h'.1, h2⟩, h3⟩

theorem E_yu (r0 c0 : ℤ) : E r0 c0 (sY r0 c0) (sU r0 c0) = true :=
  E_true_of _ _ _ _ (by simp [hex_adj, sY, sU])
theorem E_yv (r0 c0 : ℤ) : E r0 c0 (sY r0 c0) (sV r0 c0) = true :=
  E_true_of _ _ _ _ (by simp [hex_adj, sY, sV])
theorem E_uy (r0 c0 : ℤ) : E r0 c0 (sU r0 c0) (sY r0 c0) = true :=
  E_true_of _ _ _ _ (by simp [hex_adj, sY, sU])
theorem E_vy (r0 c0 : ℤ) : E r0 c0 (sV r0 c0) (sY r0 c0) = true :=
  E_true_of _ _ _ _ (by simp [hex_adj, sY, sV])
theorem E_uv (r0 c0 : ℤ) : E r0 c0 (sU r0 c0) (sV r0 c0) = false :=
  E_false_of _ _ _ _ (by simp [hex_adj, sU, sV]) (by simp [IsOut, sU]) (by simp [sU, sO]) (by simp [sV, sO])
theorem E_vu (r0 c0 : ℤ) : E r0 c0 (sV r0 c0) (sU r0 c0) = false :=
  E_false_of _ _ _ _ (by simp [hex_adj, sU, sV]) (by simp [IsOut, sV]) (by simp [sV, sO]) (by simp [sU, sO])
theorem E_uu (r0 c0 : ℤ) : E r0 c0 (sU r0 c0) (sU r0 c0) = false :=
  E_false_of _ _ _ _ (by simp [hex_adj, sU]) (by simp [IsOut, sU]) (by simp [sU, sO]) (by simp [sU, sO])
theorem E_vv (r0 c0 : ℤ) : E r0 c0 (sV r0 c0) (sV r0 c0) = false :=
  E_false_of _ _ _ _ (by simp [hex_adj, sV]) (by simp [IsOut, sV]) (by simp [sV, sO]) (by simp [sV, sO])
theorem E_yy (r0 c0 : ℤ) : E r0 c0 (sY r0 c0) (sY r0 c0) = false :=
  E_false_of _ _ _ _ (by simp [hex_adj, sY]) (by simp [IsOut, sY]) (by simp [sY, sO]) (by simp [sY, sO])

theorem sY_alive {a b : ℕ} {r0 c0 : ℤ} (h0r : 0 ≤ r0) (har : r0 < a) (h0c : 0 ≤ c0) (hcb : c0 < b) :
    sY r0 c0 ∈ alive a b r0 c0 := by
  rw [mem_alive_iff]; simp only [InPatch, IsOut, Done, gr, gc, sY, Fin.val_one]; omega
theorem sU_alive {a b : ℕ} {r0 c0 : ℤ} (h0r : 0 ≤ r0) (har : r0 < a) (h0c : 0 ≤ c0) (hcb : c0 < b) :
    sU r0 c0 ∈ alive a b r0 c0 := by
  rw [mem_alive_iff]; simp only [InPatch, IsOut, Done, gr, gc, sU, Fin.val_zero]; omega
theorem sV_alive {a b : ℕ} {r0 c0 : ℤ} (h0r : 0 ≤ r0) (har : r0 < a) (h0c : 0 ≤ c0) (hcb : c0 < b) :
    sV r0 c0 ∈ alive a b r0 c0 := by
  rw [mem_alive_iff]; simp only [InPatch, IsOut, Done, gr, gc, sV, Fin.val_zero]; omega


section step
variable {a b : ℕ} {r0 c0 : ℤ} (h0r : 0 ≤ r0) (har : r0 < a) (h0c : 0 ≤ c0) (hcb : c0 < b)
include h0r har h0c hcb


/-- The neighbourhood of the Y site of the gadget. -/
theorem nbr_y (p : Site) (hp : p ∈ alive a b r0 c0) (hy : p ≠ sY r0 c0) (hu : p ≠ sU r0 c0)
    (hv : p ≠ sV r0 c0) : E r0 c0 (sY r0 c0) p = decide (p = sO r0 (c0 - 1)) := by
  rw [mem_alive_iff] at hp
  obtain ⟨i, j, s⟩ := p
  have hs := s.isLt
  simp only [E, hex_adj, site_eq, sO, sY, sU, sV, IsOut, Done, GAdj, gr, gc, InPatch, Fin.val_one, Fin.val_zero,
    ne_eq] at *
  rw [Bool.eq_iff_iff]
  simp only [Bool.or_eq_true, decide_eq_true_eq, true_and, and_true]
  constructor <;> intro h <;> omega

/-- The neighbourhood of the U site of the gadget. -/
theorem nbr_u' (p : Site) (hp : p ∈ alive a b r0 c0) (hy : p ≠ sY r0 c0) (hu : p ≠ sU r0 c0)
    (hv : p ≠ sV r0 c0) : E r0 c0 (sU r0 c0) p = true ↔ (p = sO r0 (c0 - 1) ∨ p = sO r0 c0) := by
  constructor
  · intro h
    rw [mem_alive_iff] at hp
    obtain ⟨i, j, s⟩ := p
    have hs := s.isLt
    simp only [E, hex_adj, Bool.or_eq_true, decide_eq_true_eq] at h
    simp only [site_eq, sO, sY, sU, sV, IsOut, Done, GAdj, gr, gc, InPatch, Fin.val_one, Fin.val_zero,
      ne_eq, true_and, and_true] at *
    omega
  · rintro (rfl | rfl) <;>
    · simp only [E, hex_adj, sO, sU, Bool.or_eq_true, decide_eq_true_eq, Fin.val_one, Fin.val_zero]
      left; left; left; right
      simp only [true_and, and_true]
      first | omega | simp | (simp; omega)
/-- The neighbourhood of the V site of the gadget. -/
theorem nbr_v' (p : Site) (hp : p ∈ alive a b r0 c0) (hy : p ≠ sY r0 c0) (hu : p ≠ sU r0 c0)
    (hv : p ≠ sV r0 c0) : E r0 c0 (sV r0 c0) p = true ↔ (p = sO (r0 - 1) c0 ∨ p = sY r0 (c0 + 1)) := by
  constructor
  · intro h
    rw [mem_alive_iff] at hp
    obtain ⟨i, j, s⟩ := p
    have hs := s.isLt
    simp only [E, hex_adj, Bool.or_eq_true, decide_eq_true_eq] at h
    simp only [site_eq, sO, sY, sU, sV, IsOut, Done, GAdj, gr, gc, InPatch, Fin.val_one, Fin.val_zero,
      ne_eq, true_and, and_true] at *
    omega
  · rintro (rfl | rfl) <;>
    · simp only [E, hex_adj, sO, sY, sV, Bool.or_eq_true, decide_eq_true_eq, Fin.val_one, Fin.val_zero]
      left; left; left; right
      simp only [true_and, and_true]
      first | omega | simp | (simp; omega)
-- The edges after gadget `(r0, c0)`: the old ones and the pairs AB, CB, BD.
set_option maxHeartbeats 2000000 in
theorem E_next' (p q : Site) (hp : p ∈ alive a b r0 (c0 + 1)) (hq : q ∈ alive a b r0 (c0 + 1)) :
    E r0 (c0 + 1) p q = true ↔ (E r0 c0 p q = true ∨
      (p = sO r0 (c0 - 1) ∧ q = sO r0 c0) ∨ (p = sO r0 c0 ∧ q = sO r0 (c0 - 1)) ∨
      (p = sO (r0 - 1) c0 ∧ q = sO r0 c0) ∨ (p = sO r0 c0 ∧ q = sO (r0 - 1) c0) ∨
      (p = sO r0 c0 ∧ q = sY r0 (c0 + 1)) ∨ (p = sY r0 (c0 + 1) ∧ q = sO r0 c0)) := by
  constructor
  · intro h
    simp only [E, Bool.or_eq_true] at h
    rcases h with ((h | h) | h) | h
    · left; simp only [E, h, Bool.true_or]
    · rw [mem_alive_iff] at hp hq
      obtain ⟨i, j, s⟩ := p
      obtain ⟨i', j', s'⟩ := q
      have hs := s.isLt
      have hs' := s'.isLt
      simp only [E, Bool.or_eq_true, decide_eq_true_eq] at h ⊢
      simp only [site_eq, sO, sY, IsOut, Done, GAdj, gr, gc, InPatch, Fin.val_one, Fin.val_zero,
        ne_eq, true_and, and_true] at *
      by_cases hd : (((i + 1) / 2 < r0 ∨ (i + 1) / 2 = r0 ∧ j + (i + 1) / 2 - (i % 2 + 1 - ↑↑s) / 2 < c0) ∧
          ((i' + 1) / 2 < r0 ∨ (i' + 1) / 2 = r0 ∧ j' + (i' + 1) / 2 - (i' % 2 + 1 - ↑↑s') / 2 < c0))
      · left; left; left; right; omega
      · right
        obtain ⟨⟨hs1, hi2⟩, ⟨hs1', hi2'⟩, hd1, hd2, hg⟩ := h
        by_cases hdp : ((i + 1) / 2 < r0 ∨ (i + 1) / 2 = r0 ∧ j + (i + 1) / 2 - (i % 2 + 1 - ↑↑s) / 2 < c0)
        · have e : i' = 2 * r0 ∧ j' = c0 - r0 := by omega
          obtain ⟨rfl, rfl⟩ := e
          have : (i = 2 * r0 ∧ j = c0 - 1 - r0) ∨ (i = 2 * (r0 - 1) ∧ j = c0 - (r0 - 1)) := by omega
          omega
        · have e : i = 2 * r0 ∧ j = c0 - r0 := by omega
          obtain ⟨rfl, rfl⟩ := e
          have : (i' = 2 * r0 ∧ j' = c0 - 1 - r0) ∨ (i' = 2 * (r0 - 1) ∧ j' = c0 - (r0 - 1)) := by omega
          omega
    · simp only [decide_eq_true_eq] at h
      obtain ⟨rfl, rfl⟩ := h
      right; right; right; right; right; left; exact ⟨by rw [add_sub_cancel_right], rfl⟩
    · simp only [decide_eq_true_eq] at h
      obtain ⟨rfl, rfl⟩ := h
      right; right; right; right; right; right; exact ⟨rfl, by rw [add_sub_cancel_right]⟩
  · rintro (h | ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩)
    · rw [mem_alive_iff] at hp hq
      obtain ⟨i, j, s⟩ := p
      obtain ⟨i', j', s'⟩ := q
      have hs := s.isLt
      have hs' := s'.isLt
      simp only [E, hex_adj, Bool.or_eq_true, decide_eq_true_eq] at h ⊢
      simp only [site_eq, sO, sY, sU, sV, IsOut, Done, GAdj, gr, gc, InPatch, Fin.val_one, Fin.val_zero,
        ne_eq, true_and, and_true] at *
      rcases h with ((h | h) | h) | h
      · left; left; left; exact h
      · left; left; right; omega
      · exfalso; omega
      · exfalso; omega
    all_goals
      simp only [E, hex_adj, Bool.or_eq_true, decide_eq_true_eq]
      simp only [site_eq, sO, sY, IsOut, Done, GAdj, gr, gc, Fin.val_one, Fin.val_zero, true_and, and_true]
      first | (left; left; right; omega) | (left; right; omega) | (right; omega) | simp | omega

end step
end GraphState.HexSweep
