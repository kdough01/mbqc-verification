import MBQCDiscoveries.Universality.ClusterFromHexagonal.Solution.HexSweep
/-! One gadget step of the sweep: state `(r0, c0)` to state `(r0, c0 + 1)`. -/
namespace GraphState.HexSweep
open GraphState HexPatch HexGraph

theorem alive_next {a b : ℕ} {r0 c0 : ℤ} (h0r : 0 ≤ r0) (har : r0 < a) (h0c : 0 ≤ c0) (hcb : c0 < b) :
    (((alive a b r0 c0).erase (sY r0 c0)).erase (sV r0 c0)).erase (sU r0 c0) = alive a b r0 (c0 + 1) := by
  ext ⟨i, j, s⟩
  have hs := s.isLt
  simp only [Finset.mem_erase, mem_alive_iff, ne_eq, site_eq, sY, sU, sV, InPatch, IsOut, Done, gr, gc,
    Fin.val_one, Fin.val_zero]
  omega

set_option maxHeartbeats 4000000 in
theorem gadget_step {a b : ℕ} {r0 c0 : ℤ} (h0r : 0 ≤ r0) (har : r0 < a) (h0c : 0 ≤ c0) (hcb : c0 < b) :
    (gadOps r0.toNat c0.toNat).foldlM (fun G op => op.step G) (mk (alive a b r0 c0) (E r0 c0)) =
      some (mk (alive a b r0 (c0 + 1)) (E r0 (c0 + 1))) := by
  have er : ((r0.toNat : ℕ) : ℤ) = r0 := Int.toNat_of_nonneg h0r
  have ec : ((c0.toNat : ℕ) : ℤ) = c0 := Int.toNat_of_nonneg h0c
  have hY := sY_alive h0r har h0c hcb
  have hU := sU_alive h0r har h0c hcb
  have hV := sV_alive h0r har h0c hcb
  have dYU : sU r0 c0 ≠ sY r0 c0 := by simp [sU, sY]
  have dYV : sV r0 c0 ≠ sY r0 c0 := by simp [sV, sY]
  have dUV : sU r0 c0 ≠ sV r0 c0 := by simp [sU, sV]
  have hU1 : sU r0 c0 ∈ (alive a b r0 c0).erase (sY r0 c0) := Finset.mem_erase.2 ⟨dYU, hU⟩
  have hV1 : sV r0 c0 ∈ (alive a b r0 c0).erase (sY r0 c0) := Finset.mem_erase.2 ⟨dYV, hV⟩
  have hU2 : sU r0 c0 ∈ ((alive a b r0 c0).erase (sY r0 c0)).erase (sV r0 c0) := Finset.mem_erase.2 ⟨dUV, hU1⟩
  simp only [gadOps, gy, gu, gv, er, ec, List.foldlM_cons, List.foldlM_nil, step_lc _ _ _ hY,
    step_measureZ _ _ _ hY, step_lc _ _ _ hU1, step_lc _ _ _ hV1, step_measureZ _ _ _ hV1,
    step_measureZ _ _ _ hU2, bind, Option.bind, pure]
  congr 1
  apply mk_eq_of _ _ _ _ (alive_next h0r har h0c hcb)
  intro p hp q hq
  have hp' := hp
  have hq' := hq
  rw [alive_next h0r har h0c hcb] at hp' hq'
  simp only [Finset.mem_erase, ne_eq] at hp hq
  obtain ⟨pu, pv, py, p0⟩ := hp
  obtain ⟨qu, qv, qy, q0⟩ := hq
  have ny : ∀ x ∈ alive a b r0 c0, x ≠ sY r0 c0 → x ≠ sU r0 c0 → x ≠ sV r0 c0 → x ≠ sY r0 c0 := fun _ _ h _ _ => h
  have nyp := nbr_y h0r har h0c hcb p p0 py pu pv
  have nyq := nbr_y h0r har h0c hcb q q0 qy qu qv
  have nup : E r0 c0 (sU r0 c0) p = decide (p = sO r0 (c0 - 1) ∨ p = sO r0 c0) := by
    rw [Bool.eq_iff_iff, decide_eq_true_eq]; exact nbr_u' h0r har h0c hcb p p0 py pu pv
  have nuq : E r0 c0 (sU r0 c0) q = decide (q = sO r0 (c0 - 1) ∨ q = sO r0 c0) := by
    rw [Bool.eq_iff_iff, decide_eq_true_eq]; exact nbr_u' h0r har h0c hcb q q0 qy qu qv
  have nvp : E r0 c0 (sV r0 c0) p = decide (p = sO (r0 - 1) c0 ∨ p = sY r0 (c0 + 1)) := by
    rw [Bool.eq_iff_iff, decide_eq_true_eq]; exact nbr_v' h0r har h0c hcb p p0 py pu pv
  have nvq : E r0 c0 (sV r0 c0) q = decide (q = sO (r0 - 1) c0 ∨ q = sY r0 (c0 + 1)) := by
    rw [Bool.eq_iff_iff, decide_eq_true_eq]; exact nbr_v' h0r har h0c hcb q q0 qy qu qv
  have hn : E r0 (c0 + 1) p q = (E r0 c0 p q || decide (
      (p = sO r0 (c0 - 1) ∧ q = sO r0 c0) ∨ (p = sO r0 c0 ∧ q = sO r0 (c0 - 1)) ∨
      (p = sO (r0 - 1) c0 ∧ q = sO r0 c0) ∨ (p = sO r0 c0 ∧ q = sO (r0 - 1) c0) ∨
      (p = sO r0 c0 ∧ q = sY r0 (c0 + 1)) ∨ (p = sY r0 (c0 + 1) ∧ q = sO r0 c0))) := by
    rw [Bool.eq_iff_iff, Bool.or_eq_true, decide_eq_true_eq]; exact E_next' h0r har h0c hcb p q hp' hq'
  have p1 : p ∈ (alive a b r0 c0).erase (sY r0 c0) := Finset.mem_erase.2 ⟨py, p0⟩
  have q1 : q ∈ (alive a b r0 c0).erase (sY r0 c0) := Finset.mem_erase.2 ⟨qy, q0⟩
  have y1 : sY r0 c0 ∉ (alive a b r0 c0).erase (sY r0 c0) := Finset.notMem_erase _ _
  rw [hn]
  simp only [lcE, nyp, nyq, nup, nuq, nvp, nvq, E_yu, E_yv, E_uy, E_vy, E_uv, E_vu, E_uu, E_vv, E_yy, p0, q0,
    p1, q1, hY, hU1, hV1, y1, dYU, dYV, dUV, Ne.symm dYU, Ne.symm dYV, Ne.symm dUV, ne_eq, not_false_eq_true,
    decide_true, decide_false, Bool.true_and, Bool.and_true, Bool.false_and, Bool.and_false, Ne.symm pu,
    Ne.symm pv, Ne.symm qu, Ne.symm qv, pu, pv, qu, qv, Bool.xor_false, Bool.false_xor, decide_not]
  have dAB : sO r0 (c0 - 1) ≠ sO r0 c0 := by simp only [sO, sY, ne_eq, Prod.mk.injEq]; omega
  have dAC : sO r0 (c0 - 1) ≠ sO (r0 - 1) c0 := by simp only [sO, ne_eq, Prod.mk.injEq]; omega
  have dAD : sO r0 (c0 - 1) ≠ sY r0 (c0 + 1) := by simp only [sO, sY, ne_eq, Prod.mk.injEq]; omega
  have dBC : sO r0 c0 ≠ sO (r0 - 1) c0 := by simp only [sO, sY, ne_eq, Prod.mk.injEq]; omega
  have dBD : sO r0 c0 ≠ sY r0 (c0 + 1) := by simp only [sO, sY, ne_eq, Prod.mk.injEq]; omega
  have dCD : sO (r0 - 1) c0 ≠ sY r0 (c0 + 1) := by simp only [sO, sY, ne_eq, Prod.mk.injEq]; omega
  have key : ∀ x : Site, x = sO r0 (c0 - 1) ∨ x = sO r0 c0 ∨ x = sO (r0 - 1) c0 ∨ x = sY r0 (c0 + 1) ∨
      (x ≠ sO r0 (c0 - 1) ∧ x ≠ sO r0 c0 ∧ x ≠ sO (r0 - 1) c0 ∧ x ≠ sY r0 (c0 + 1)) := by intro x; tauto
  have := Ne.symm dAB; have := Ne.symm dAC; have := Ne.symm dAD; have := Ne.symm dBC; have := Ne.symm dBD
  have := Ne.symm dCD
  rcases key p with rfl | rfl | rfl | rfl | ⟨pA, pB, pC, pD⟩ <;>
    rcases key q with rfl | rfl | rfl | rfl | ⟨qA, qB, qC, qD⟩ <;> simp [*] <;>
    · simp only [E, hex_adj, Bool.or_eq_false_iff, decide_eq_false_iff_not, sO, sY, IsOut, Done, GAdj, gr, gc,
        site_eq, Fin.val_one]
      omega

/-- The source graph is the state before gadget `(0, 0)`. -/
theorem start (a b : ℕ) : source hexagonal (patch a b) = mk (alive a b 0 0) (E 0 0) := by
  rw [source_eq]
  apply mk_eq_of
  · ext ⟨i, j, s⟩
    have hs := s.isLt
    simp only [mem_alive_iff, mem_patch, InPatch, IsOut, Done, gr, gc]
    omega
  · rintro ⟨i, j, s⟩ hp ⟨i', j', s'⟩ hq
    rw [mem_patch] at hp hq
    have hs := s.isLt
    have hs' := s'.isLt
    simp only [InPatch] at hp hq
    simp only [E]
    have h1 : decide (IsOut (i, j, s) ∧ IsOut (i', j', s') ∧ Done 0 0 (gr (i, j, s)) (gc (i, j, s)) ∧
        Done 0 0 (gr (i', j', s')) (gc (i', j', s')) ∧ GAdj (i, j, s) (i', j', s')) = false := by
      simp only [decide_eq_false_iff_not]
      rintro ⟨-, -, h3, -⟩
      simp only [Done, gr, gc] at h3
      omega
    have h2 : decide ((i, j, s) = sO 0 (0 - 1) ∧ (i', j', s') = sY 0 0) = false := by
      simp only [decide_eq_false_iff_not, site_eq, sO, sY]
      rintro ⟨⟨h4, h5, -⟩, -⟩
      omega
    have h3 : decide ((i', j', s') = sO 0 (0 - 1) ∧ (i, j, s) = sY 0 0) = false := by
      simp only [decide_eq_false_iff_not, site_eq, sO, sY]
      rintro ⟨⟨h4, h5, -⟩, -⟩
      omega
    rw [h1, h2, h3]; simp

end GraphState.HexSweep
