import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexStep
/-! The whole sweep: rows of gadgets, the wrap from one row to the next, and the final graph. -/
namespace GraphState.HexSweep
open GraphState HexPatch HexGraph

theorem patch_gc {a b : ℕ} {p : Site} (hp : p ∈ patch a b) : 0 ≤ gc p ∧ gc p < b := by
  rw [mem_patch] at hp
  obtain ⟨i, j, s⟩ := p
  have hs := s.isLt
  simp only [InPatch, gc] at *
  omega

theorem patch_gr {a b : ℕ} {p : Site} (hp : p ∈ patch a b) : 0 ≤ gr p ∧ gr p < a := by
  rw [mem_patch] at hp
  obtain ⟨i, j, s⟩ := p
  have hs := s.isLt
  simp only [InPatch, gr] at *
  omega

theorem done_wrap {b : ℕ} {r0 r c : ℤ} (h0 : 0 ≤ c) (h1 : c < b) : Done r0 b r c ↔ Done (r0 + 1) 0 r c := by
  simp only [Done]; omega

theorem sY_notMem {a b : ℕ} (r0 : ℤ) : sY r0 b ∉ patch a b := by
  rw [mem_patch]; simp only [InPatch, sY, Fin.val_one]; omega

theorem sO_notMem {a b : ℕ} (r0 : ℤ) : sO (r0 + 1) (0 - 1) ∉ patch a b := by
  rw [mem_patch]; simp only [InPatch, sO, Fin.val_one]; omega

theorem E_wrap {a b : ℕ} (r0 : ℤ) (p q : Site) (hp : p ∈ patch a b) (hq : q ∈ patch a b) :
    E r0 b p q = E (r0 + 1) 0 p q := by
  have nY : ∀ x ∈ patch a b, x ≠ sY r0 b := fun x hx h => sY_notMem (a := a) r0 (h ▸ hx)
  have nO : ∀ x ∈ patch a b, x ≠ sO (r0 + 1) (0 - 1) := fun x hx h => sO_notMem (a := a) (b := b) r0 (h ▸ hx)
  obtain ⟨gp0, gp1⟩ := patch_gc hp
  obtain ⟨gq0, gq1⟩ := patch_gc hq
  have d1 := done_wrap (r0 := r0) (r := gr p) gp0 gp1
  have d2 := done_wrap (r0 := r0) (r := gr q) gq0 gq1
  unfold E
  have f1 : decide (p = sO r0 (b - 1) ∧ q = sY r0 b) = false := by simp [nY q hq]
  have f2 : decide (q = sO r0 (b - 1) ∧ p = sY r0 b) = false := by simp [nY p hp]
  have f3 : decide (p = sO (r0 + 1) (0 - 1) ∧ q = sY (r0 + 1) 0) = false := by
    simp only [decide_eq_false_iff_not]; exact fun h => nO p hp h.1
  have f4 : decide (q = sO (r0 + 1) (0 - 1) ∧ p = sY (r0 + 1) 0) = false := by
    simp only [decide_eq_false_iff_not]; exact fun h => nO q hq h.1
  rw [f1, f2, f3, f4]
  simp only [d1, d2]

theorem alive_wrap (a b : ℕ) (r0 : ℤ) : alive a b r0 b = alive a b (r0 + 1) 0 := by
  ext p
  constructor
  · intro h
    have hp : p ∈ patch a b := (Finset.mem_filter.1 h).1
    obtain ⟨g0, g1⟩ := patch_gc hp
    simp only [alive, Finset.mem_filter] at h ⊢
    rw [← done_wrap g0 g1]; exact h
  · intro h
    have hp : p ∈ patch a b := (Finset.mem_filter.1 h).1
    obtain ⟨g0, g1⟩ := patch_gc hp
    simp only [alive, Finset.mem_filter] at h ⊢
    rw [done_wrap g0 g1]; exact h

theorem wrap (a b : ℕ) (r0 : ℤ) :
    mk (alive a b r0 b) (E r0 b) = mk (alive a b (r0 + 1) 0) (E (r0 + 1) 0) := by
  apply mk_eq_of _ _ _ _ (alive_wrap a b r0)
  intro p hp q hq
  exact E_wrap r0 p q (Finset.mem_filter.1 hp).1 (Finset.mem_filter.1 hq).1

theorem row_run {a b : ℕ} (r : ℕ) (hr : r < a) : ∀ c ≤ b,
    ((List.range c).flatMap fun c => gadOps r c).foldlM (fun G op => op.step G)
      (mk (alive a b r 0) (E r 0)) = some (mk (alive a b r c) (E r c)) := by
  intro c
  induction c with
  | zero => intro _; rfl
  | succ c ih =>
    intro hc
    rw [List.range_succ, List.flatMap_append, List.foldlM_append, ih (by omega)]
    have g := gadget_step (a := a) (b := b) (r0 := (r : ℤ)) (c0 := (c : ℤ)) (by omega) (by omega)
      (by omega) (by omega)
    simp only [Int.toNat_natCast] at g
    simp only [List.flatMap_cons, List.flatMap_nil, List.append_nil, Option.bind_eq_bind, Option.bind_some]
    rw [show (((c + 1 : ℕ)) : ℤ) = (c : ℤ) + 1 by push_cast; rfl]
    exact g

theorem all_run (a b : ℕ) : ∀ r ≤ a,
    ((List.range r).flatMap fun r => (List.range b).flatMap fun c => gadOps r c).foldlM
      (fun G op => op.step G) (mk (alive a b 0 0) (E 0 0)) = some (mk (alive a b r 0) (E r 0)) := by
  intro r
  induction r with
  | zero => intro _; rfl
  | succ r ih =>
    intro hr
    rw [List.range_succ, List.flatMap_append, List.foldlM_append, ih (by omega)]
    simp only [List.flatMap_cons, List.flatMap_nil, List.append_nil, Option.bind_eq_bind, Option.bind_some]
    rw [row_run r (by omega) b le_rfl, wrap]
    push_cast; rfl

end GraphState.HexSweep
