import Mathlib.Data.Complex.Exponential
import Mathlib.Data.Complex.Trigonometric
import Mathlib.Data.Complex.Norm
import Mathlib.Data.Matrix.Mul
import Mathlib.Data.Matrix.ConjTranspose
import Mathlib.Data.Real.Sqrt
import Mathlib.Data.Fintype.Pi
import Mathlib.Analysis.SpecialFunctions.Trigonometric.Basic
import MBQC.Defs.Pattern

/-!
# The semantics of a measurement pattern (vetted vocabulary, DAG node `def.pattern_semantics`)

What a pattern (`MBQC.Defs.Pattern`, its syntax) does to quantum states, so that transfer theorems
("the pattern implements the circuit's unitary up to a global phase, on every input, in every
branch") can be stated. Pure states in the computational basis of the qubits a pattern names;
|0⟩ is the bit `false`. Angles are in units of π, as in Graphix; since the syntax stores them as
`Float`, every definition takes `θ : Float → ℝ`, the reading of a stored angle as a real number.

The measurement calculus of Danos, Kashefi and Panangaden, with one reading made explicit:
* every qubit that is not an input starts in |+⟩ (`prepare`), so `N` is the identity in `cmdOp`
  (patterns do not reuse qubit names);
* a measurement with signals is `ᵗ[M_i^α]ˢ = M_i^α X_i^s Z_i^t`: the Pauli signals are applied,
  then the qubit is measured in the basis of its plane at angle α (`measVec`, Graphix's
  convention), and the measured qubit is reset to |0⟩ so that `readout` can drop it;
* `branch θ P o` is the (unnormalized) map from the input qubits to the output qubits when the
  measured qubits give the outcomes `o` (`true` = the second outcome, the `-` one).

These are definitions: whether they say what Graphix does is a person's review (the node's
faithfulness), which the definitions' docstrings make checkable line by line.
-/

noncomputable section

namespace MBQC.Semantics

open MBQC.Defs Matrix

/-- The qubits one command names. -/
def cmdQubits : Cmd → List ℕ
  | .N i => [i]
  | .E i j => [i, j]
  | .M i _ _ _ _ => [i]
  | .X i _ => [i]
  | .Z i _ => [i]

/-- Every qubit of the pattern: its inputs, its outputs and every qubit a command names. -/
def register (P : Pattern) : Finset ℕ :=
  (P.inputs ++ P.outputs ++ P.cmds.flatMap cmdQubits).toFinset

/-- The input qubits. -/
def inputSet (P : Pattern) : Finset ℕ := P.inputs.toFinset

/-- The output qubits. -/
def outputSet (P : Pattern) : Finset ℕ := P.outputs.toFinset

/-- The measured qubits. -/
def measured (P : Pattern) : Finset ℕ :=
  (P.cmds.filterMap fun
    | .M i _ _ _ _ => some i
    | _ => none).toFinset

/-- Computational-basis states of the qubits in `s`: one bit per qubit (|0⟩ = `false`). -/
abbrev Bits (s : Finset ℕ) := s → Bool

/-- Linear maps from the qubits in `s` to the qubits in `t`, as matrices in the computational basis. -/
abbrev QOp (t s : Finset ℕ) := Matrix (Bits t) (Bits s) ℂ

/-- Qubit `q`'s bit in a basis state (`false` when `q` is not one of its qubits). -/
def bitOf {s : Finset ℕ} (x : Bits s) (q : ℕ) : Bool :=
  if h : q ∈ s then x ⟨q, h⟩ else false

/-- `U`, a one-qubit matrix indexed by the bitOf, acting on qubit `q`; the identity on every other qubit. -/
def on1 {s : Finset ℕ} (q : ℕ) (U : Matrix Bool Bool ℂ) : QOp s s :=
  Matrix.of fun x y =>
    if ∀ r : s, (r : ℕ) ≠ q → x r = y r then
      (if q ∈ s then U (bitOf x q) (bitOf y q) else if x = y then 1 else 0)
    else 0

/-- CZ between qubits `i` and `j`: the phase -1 when both are 1. -/
def cz {s : Finset ℕ} (i j : ℕ) : QOp s s :=
  Matrix.diagonal fun x => if (bitOf x i && bitOf x j) = true then -1 else 1

/-- Pauli X. -/
def pauliX : Matrix Bool Bool ℂ := Matrix.of fun a b => if a = b then 0 else 1

/-- Pauli Z. -/
def pauliZ : Matrix Bool Bool ℂ := Matrix.diagonal fun a => if a = true then -1 else 1

/-- `M` if `p`, the identity otherwise (a Pauli raised to a signal). -/
def powBit (M : Matrix Bool Bool ℂ) (p : Bool) : Matrix Bool Bool ℂ := if p = true then M else 1

/-- The parity of the outcomes of the qubits in `dom` (a signal). -/
def signal (o : ℕ → Bool) (dom : List ℕ) : Bool := dom.foldl (fun acc i => acc != o i) false

/-- The basis vector of a measurement in `plane` at `a`·π for one outcome (`false` = `+`), as in Graphix:
* XY: (|0⟩ + e^{iπa}|1⟩)/√2 and (|0⟩ - e^{iπa}|1⟩)/√2, eigenvectors of cos(πa) X + sin(πa) Y;
* YZ: cos(πa/2)|0⟩ + i sin(πa/2)|1⟩ and sin(πa/2)|0⟩ - i cos(πa/2)|1⟩, of cos(πa) Z + sin(πa) Y;
* XZ: cos(πa/2)|0⟩ + sin(πa/2)|1⟩ and sin(πa/2)|0⟩ - cos(πa/2)|1⟩, of cos(πa) Z + sin(πa) X. -/
def measVec (plane : Plane) (a : ℝ) (outcome : Bool) : Bool → ℂ :=
  let c : ℂ := ((Real.cos (Real.pi * a / 2) : ℝ) : ℂ)
  let s : ℂ := ((Real.sin (Real.pi * a / 2) : ℝ) : ℂ)
  let r : ℂ := (((Real.sqrt 2)⁻¹ : ℝ) : ℂ)
  let ph : ℂ := Complex.exp (((Real.pi * a : ℝ) : ℂ) * Complex.I)
  match plane, outcome with
  | .XY, false => fun b => if b = true then r * ph else r
  | .XY, true => fun b => if b = true then -(r * ph) else r
  | .YZ, false => fun b => if b = true then Complex.I * s else c
  | .YZ, true => fun b => if b = true then -(Complex.I * c) else s
  | .XZ, false => fun b => if b = true then s else c
  | .XZ, true => fun b => if b = true then -c else s

/-- Measuring with this outcome and resetting the qubit to |0⟩: the one-qubit map |0⟩⟨m|. -/
def measOp (plane : Plane) (a : ℝ) (outcome : Bool) : Matrix Bool Bool ℂ :=
  Matrix.of fun x y => if x = true then 0 else star (measVec plane a outcome y)

/-- One command's operator on the register `s`, in the branch where the measured qubits gave `o`.
`ᵗ[M_i^α]ˢ = M_i^α X_i^s Z_i^t`: Z^t first, then X^s, then the measurement. -/
def cmdOp (θ : Float → ℝ) (o : ℕ → Bool) {s : Finset ℕ} : Cmd → QOp s s
  | .N _ => 1
  | .E i j => cz i j
  | .M i plane angle sDom tDom =>
      on1 i (measOp plane (θ angle) (o i)) * on1 i (powBit pauliX (signal o sDom)) *
        on1 i (powBit pauliZ (signal o tDom))
  | .X i dom => on1 i (powBit pauliX (signal o dom))
  | .Z i dom => on1 i (powBit pauliZ (signal o dom))

/-- The commands, in execution order, as one operator on the register. -/
def runCmds (θ : Float → ℝ) (o : ℕ → Bool) (P : Pattern) : QOp (register P) (register P) :=
  P.cmds.foldl (fun acc c => cmdOp θ o c * acc) 1

/-- The input state on the input qubits, and every other qubit of the register in |+⟩. -/
def prepare (P : Pattern) : QOp (register P) (inputSet P) :=
  Matrix.of fun x y =>
    if ∀ q ∈ P.inputs, bitOf x q = bitOf y q then
      (((Real.sqrt 2)⁻¹ : ℝ) : ℂ) ^ ((register P).card - (inputSet P).card)
    else 0

/-- The output qubits, once every other qubit has been measured (and reset to |0⟩): those are dropped. -/
def readout (P : Pattern) : QOp (outputSet P) (register P) :=
  Matrix.of fun y x =>
    if (∀ q ∈ P.outputs, bitOf x q = bitOf y q) ∧ (∀ q ∈ register P, q ∉ P.outputs → bitOf x q = false) then 1
    else 0

/-- The pattern's map from its inputs to its outputs in the branch with outcomes `o` (unnormalized: its squared
norm on a state is the probability of the branch). -/
def branch (θ : Float → ℝ) (P : Pattern) (o : ℕ → Bool) : QOp (outputSet P) (inputSet P) :=
  readout P * runCmds θ o P * prepare P

/-- The pattern implements `U` up to a global phase, in every branch and with every branch equally likely: for
every outcome of its measurements, its map is `c • U` with `‖c‖ = 2^(-m/2)`, m measurements (strong determinism). -/
def Implements (θ : Float → ℝ) (P : Pattern) (U : QOp (outputSet P) (inputSet P)) : Prop :=
  ∀ r : Bits (measured P), ∃ c : ℂ,
    ‖c‖ = ((Real.sqrt 2)⁻¹) ^ (measured P).card ∧ branch θ P (bitOf r) = c • U

/-- Strongly deterministic: it implements some map in the sense of `Implements`. -/
def Deterministic (θ : Float → ℝ) (P : Pattern) : Prop :=
  ∃ U : QOp (outputSet P) (inputSet P), Implements θ P U

/-- `U` is an isometry, `U† U = 1` (a unitary when inputs and outputs have the same size). -/
def IsIsometry {t s : Finset ℕ} (U : QOp t s) : Prop := Uᴴ * U = 1

/-- The probability of the branch `o` on the input state `ψ`: the squared norm of `branch θ P o ψ`. -/
def branchProb (θ : Float → ℝ) (P : Pattern) (o : ℕ → Bool) (ψ : Bits (inputSet P) → ℂ) : ℝ :=
  ∑ y, Complex.normSq (Matrix.mulVec (branch θ P o) ψ y)

/-- The heralded success probability on `ψ`: the total probability of the outcomes `good` accepts. -/
def successProb (θ : Float → ℝ) (P : Pattern) (good : Bits (measured P) → Bool)
    (ψ : Bits (inputSet P) → ℂ) : ℝ :=
  ∑ r, if good r = true then branchProb θ P (bitOf r) ψ else 0

/-- J(α) = (1/√2) [[1, e^{iπα}], [1, -e^{iπα}]], the one-qubit gate one J step implements. -/
def jGate (a : ℝ) : Matrix Bool Bool ℂ :=
  let r : ℂ := (((Real.sqrt 2)⁻¹ : ℝ) : ℂ)
  let ph : ℂ := Complex.exp (((Real.pi * a : ℝ) : ℂ) * Complex.I)
  Matrix.of fun x y => if y = true then (if x = true then -(r * ph) else r * ph) else r

/-- The J pattern from input qubit `i` to output qubit `j`: N_j E_ij M_i^{-α} X_j^{s_i}. -/
def jPattern (i j : ℕ) (angle : Float) : Pattern :=
  { inputs := [i], outputs := [j], cmds := [.N j, .E i j, .M i .XY (-angle) [] [], .X j [i]] }

/-- A one-qubit matrix as a map from the single qubit `i` to the single qubit `j`. -/
def qubitMap {s t : Finset ℕ} (i j : ℕ) (U : Matrix Bool Bool ℂ) : QOp t s :=
  Matrix.of fun y x => U (bitOf y j) (bitOf x i)

/-- The basic fact the gate-by-gate transfer rests on (DAG node `core.jalpha_byproduct` in pattern form):
the J pattern implements J(α) for a reading `θ` of its angle that negates (θ (-α) = -θ α). Stated as a
proposition, not assumed: a theorem that needs it takes it as a hypothesis until it is proved. -/
def JPatternImplements (θ : Float → ℝ) : Prop :=
  (∀ a : Float, θ (-a) = -θ a) →
    ∀ (i j : ℕ) (a : Float), i ≠ j →
      Implements θ (jPattern i j a) (qubitMap i j (jGate (θ a)))

end MBQC.Semantics
