import MBQCSpec.LatticePatch
import Mathlib.Tactic

/-!
# Graphs on named sites

`mk S E`: the graph whose qubits are the names of the sites of `S` and whose edges are the pairs of `S` related by
`E`. Local complementation and removal act on `mk S E` pointwise on `E`.
-/

namespace GraphState.HexGraph

open GraphState

def mk (S : Finset Site) (E : Site → Site → Bool) : Graph :=
  ⟨S.image name, fun x y => decide (∃ p ∈ S, ∃ q ∈ S, name p = x ∧ name q = y ∧ E p q = true)⟩

theorem source_eq (L : Lattice) (P : Finset Site) : source L P = mk P L.adj := rfl

theorem mem_alive (S : Finset Site) (E : Site → Site → Bool) (p : Site) :
    name p ∈ (mk S E).alive ↔ p ∈ S := by
  simp only [mk, Finset.mem_image]
  constructor
  · rintro ⟨q, hq, h⟩; rwa [← name_injective h]
  · intro h; exact ⟨p, h, rfl⟩

theorem adj_name (S : Finset Site) (E : Site → Site → Bool) (p q : Site) :
    (mk S E).adj (name p) (name q) = decide (p ∈ S ∧ q ∈ S ∧ E p q = true) := by
  simp only [mk]
  congr 1
  apply propext
  constructor
  · rintro ⟨p', hp, q', hq, h1, h2, h3⟩
    rw [name_injective h1] at hp h3; rw [name_injective h2] at hq h3
    exact ⟨hp, hq, h3⟩
  · rintro ⟨hp, hq, h⟩; exact ⟨p, hp, q, hq, rfl, rfl, h⟩

theorem adj_not_name (S : Finset Site) (E : Site → Site → Bool) (x y : ℕ)
    (h : ¬ ((∃ p ∈ S, name p = x) ∧ (∃ q ∈ S, name q = y))) : (mk S E).adj x y = false := by
  simp only [mk, decide_eq_false_iff_not]
  rintro ⟨p, hp, q, hq, h1, h2, -⟩
  exact h ⟨⟨p, hp, h1⟩, ⟨q, hq, h2⟩⟩

/-- Two edge relations that agree on `S` give the same graph. -/
theorem mk_congr (S : Finset Site) (E E' : Site → Site → Bool) (h : ∀ p ∈ S, ∀ q ∈ S, E p q = E' p q) :
    mk S E = mk S E' := by
  simp only [mk, Graph.mk.injEq, true_and]
  funext x y
  congr 1
  apply propext
  constructor
  · rintro ⟨p, hp, q, hq, h1, h2, h3⟩; exact ⟨p, hp, q, hq, h1, h2, (h p hp q hq) ▸ h3⟩
  · rintro ⟨p, hp, q, hq, h1, h2, h3⟩; exact ⟨p, hp, q, hq, h1, h2, (h p hp q hq).symm ▸ h3⟩

theorem mk_eq_of (S S' : Finset Site) (E E' : Site → Site → Bool) (hS : S = S')
    (h : ∀ p ∈ S, ∀ q ∈ S, E p q = E' p q) : mk S E = mk S' E' := by
  subst hS; exact mk_congr S E E' h

/-- Local complementation at `v`, pointwise. -/
def lcE (S : Finset Site) (v : Site) (E : Site → Site → Bool) (p q : Site) : Bool :=
  xor (E p q) (decide (p ≠ q) && decide (p ∈ S) && decide (q ∈ S) && E v p && E v q)

theorem lc_mk (S : Finset Site) (E : Site → Site → Bool) (v : Site) (hv : v ∈ S) :
    lc (name v) (mk S E) = mk S (lcE S v E) := by
  simp only [lc]
  show Graph.mk (mk S E).alive _ = Graph.mk (mk S (lcE S v E)).alive (mk S (lcE S v E)).adj
  congr 1
  funext x y
  by_cases hx : ∃ p ∈ S, name p = x
  · by_cases hy : ∃ q ∈ S, name q = y
    · obtain ⟨p, hp, rfl⟩ := hx
      obtain ⟨q, hq, rfl⟩ := hy
      simp only [adj_name, lcE, hp, hq, hv, true_and, bne_iff_ne, ne_eq]
      cases E p q <;> cases E v p <;> cases E v q <;> by_cases hpq : p = q <;> simp [hpq, name_injective.eq_iff]
    · have h1 := adj_not_name S E x y (fun h => hy h.2)
      have h2 := adj_not_name S (lcE S v E) x y (fun h => hy h.2)
      have h3 := adj_not_name S E (name v) y (fun h => hy h.2)
      rw [h1, h2, h3]; simp
  · have h1 := adj_not_name S E x y (fun h => hx h.1)
    have h2 := adj_not_name S (lcE S v E) x y (fun h => hx h.1)
    have h3 := adj_not_name S E (name v) x (fun h => hx h.2)
    rw [h1, h2, h3]; simp

theorem remove_mk (S : Finset Site) (E : Site → Site → Bool) (v : Site) :
    remove (name v) (mk S E) = mk (S.erase v) E := by
  simp only [remove, mk, Graph.mk.injEq]
  refine ⟨(Finset.image_erase name_injective S v).symm, ?_⟩
  funext x y
  by_cases hx : x = name v
  · subst hx
    simp only [bne_self_eq_false, Bool.and_false, Bool.false_and]
    symm; simp only [decide_eq_false_iff_not]
    rintro ⟨p, hp, q, hq, h1, -⟩; exact (Finset.mem_erase.1 hp).1 (name_injective h1)
  by_cases hy : y = name v
  · subst hy
    simp only [bne_self_eq_false, Bool.and_false]
    symm; simp only [decide_eq_false_iff_not]
    rintro ⟨p, hp, q, hq, -, h2, -⟩; exact (Finset.mem_erase.1 hq).1 (name_injective h2)
  have ex : (x != name v) = true := by simpa using hx
  have ey : (y != name v) = true := by simpa using hy
  rw [ex, ey, Bool.and_true, Bool.and_true]
  congr 1; apply propext
  constructor
  · rintro ⟨p, hp, q, hq, h1, h2, h3⟩
    exact ⟨p, Finset.mem_erase.2 ⟨fun e => hx (e ▸ h1.symm), hp⟩, q,
      Finset.mem_erase.2 ⟨fun e => hy (e ▸ h2.symm), hq⟩, h1, h2, h3⟩
  · rintro ⟨p, hp, q, hq, h1, h2, h3⟩
    exact ⟨p, (Finset.mem_erase.1 hp).2, q, (Finset.mem_erase.1 hq).2, h1, h2, h3⟩

theorem step_lc (S : Finset Site) (E : Site → Site → Bool) (v : Site) (hv : v ∈ S) :
    (POp.lc v).step (mk S E) = some (mk S (lcE S v E)) := by
  simp only [POp.step, mem_alive, hv, ite_true, lc_mk S E v hv]

theorem step_measureZ (S : Finset Site) (E : Site → Site → Bool) (v : Site) (hv : v ∈ S) :
    (POp.measureZ v).step (mk S E) = some (mk (S.erase v) E) := by
  simp only [POp.step, mem_alive, hv, ite_true, remove_mk]

end GraphState.HexGraph
