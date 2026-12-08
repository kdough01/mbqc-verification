import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexChain
/-! The final graph `mk (alive a b a 0) (E a 0)` is the `a × b` grid on the output sites. -/
namespace GraphState.HexSweep
open GraphState HexPatch HexGraph

theorem go_inj {r c r' c' : ℕ} (h : go r c = go r' c') : r = r' ∧ c = c' := by
  simp only [go, sO, Prod.mk.injEq] at h
  omega

theorem alive_final (a b : ℕ) (p : Site) : p ∈ alive a b a 0 ↔ ∃ r < a, ∃ c < b, go r c = p := by
  constructor
  · intro h
    have hp : p ∈ patch a b := (Finset.mem_filter.1 h).1
    obtain ⟨g0, g1⟩ := patch_gr hp
    rw [mem_alive_iff] at h
    obtain ⟨i, j, s⟩ := p
    have hs := s.isLt
    simp only [InPatch, IsOut, Done, gr, gc] at h g0 g1
    have hi : i % 2 = 0 ∧ (s : ℕ) = 1 := by omega
    refine ⟨(i / 2).toNat, by omega, (j + i / 2).toNat, by omega, ?_⟩
    simp only [go, sO, site_eq, Fin.val_one]
    omega
  · rintro ⟨r, hr, c, hc, rfl⟩
    rw [mem_alive_iff]
    simp only [InPatch, IsOut, Done, gr, gc, go, sO, Fin.val_one, Nat.cast_one, true_and]
    omega

theorem gr_go (r c : ℕ) : gr (go r c) = r := by
  simp only [gr, go, sO]; omega

theorem gc_go (r c : ℕ) : gc (go r c) = c := by
  simp only [gc, go, sO, Fin.val_one, Nat.cast_one]; omega

theorem E_final (a : ℕ) (r c r' c' : ℕ) (hr : r < a) (hr' : r' < a) :
    E a 0 (go r c) (go r' c') =
      ((r == r' && (c + 1 == c' || c' + 1 == c)) || (c == c' && (r + 1 == r' || r' + 1 == r))) := by
  have h1 : hexagonal.adj (go r c) (go r' c') = false := by simp [hex_adj, go, sO]
  have nO : ∀ x y : ℕ, x < a → go x y ≠ sO a (0 - 1) := by
    intro x y hx h; simp only [go, sO, Prod.mk.injEq] at h; omega
  have f1 : decide (go r c = sO a (0 - 1) ∧ go r' c' = sY a 0) = false := by
    simp only [decide_eq_false_iff_not]; exact fun h => nO r c hr h.1
  have f2 : decide (go r' c' = sO a (0 - 1) ∧ go r c = sY a 0) = false := by
    simp only [decide_eq_false_iff_not]; exact fun h => nO r' c' hr' h.1
  have o1 : ∀ x y : ℕ, IsOut (go x y) := by intro x y; simp [IsOut, go, sO]
  unfold E
  rw [h1, f1, f2]
  simp only [Bool.false_or, Bool.or_false, o1, true_and, Done, GAdj, gr_go, gc_go]
  rw [Bool.eq_iff_iff]
  simp only [decide_eq_true_eq, Bool.or_eq_true, Bool.and_eq_true, beq_iff_eq]
  constructor
  · rintro ⟨-, -, h⟩; omega
  · intro h; refine ⟨by omega, by omega, by omega⟩

theorem realizes_final (a b : ℕ) :
    Realizes (mk (alive a b a 0) (E a 0)) (a * b) (grid a b) (name ∘ fun k => go (k / b) (k % b)) := by
  have hb : ∀ k < a * b, k / b < a ∧ k % b < b := by
    intro k hk
    have b0 : 0 < b := Nat.pos_of_ne_zero (by rintro rfl; simp at hk)
    exact ⟨Nat.div_lt_of_lt_mul (by rwa [Nat.mul_comm]), Nat.mod_lt _ b0⟩
  refine ⟨?_, ?_, ?_⟩
  · intro i _ j _ h
    obtain ⟨h1, h2⟩ := go_inj (name_injective h)
    rw [← Nat.div_add_mod i b, ← Nat.div_add_mod j b, h1, h2]
  · simp only [mk]
    rw [← Finset.image_image]
    congr 1
    ext p
    rw [alive_final, Finset.mem_image]
    constructor
    · rintro ⟨r, hr, c, hc, rfl⟩
      refine ⟨r * b + c, ?_, ?_⟩
      · rw [Finset.mem_range]
        calc r * b + c < r * b + b := by omega
          _ = (r + 1) * b := by ring
          _ ≤ a * b := Nat.mul_le_mul_right _ hr
      · have e1 : (r * b + c) / b = r := by
          rw [Nat.add_comm, Nat.add_mul_div_right _ _ (by omega), Nat.div_eq_of_lt hc, Nat.zero_add]
        have e2 : (r * b + c) % b = c := by
          rw [Nat.add_comm, Nat.add_mul_mod_self_right, Nat.mod_eq_of_lt hc]
        simp only [e1, e2]
    · rintro ⟨k, hk, rfl⟩
      rw [Finset.mem_range] at hk
      exact ⟨k / b, (hb k hk).1, k % b, (hb k hk).2, rfl⟩
  · intro i hi j hj
    have mi : go (i / b) (i % b) ∈ alive a b a 0 := (alive_final a b _).2 ⟨_, (hb i hi).1, _, (hb i hi).2, rfl⟩
    have mj : go (j / b) (j % b) ∈ alive a b a 0 := (alive_final a b _).2 ⟨_, (hb j hj).1, _, (hb j hj).2, rfl⟩
    simp only [Function.comp, adj_name, mi, mj, true_and, decide_eq_true_eq]
    rw [E_final a _ _ _ _ (hb i hi).1 (hb j hj).1]
    simp only [grid, Bool.decide_eq_true]

end GraphState.HexSweep
