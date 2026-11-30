import Lake
open Lake DSL

/-! The Lean side of mbqc-verification. Most of it is core Lean (`grind` for ring identities); the pattern
semantics (MBQC/Defs/Semantics.lean) and proposals that state analytic or semantic claims use Mathlib, pinned to
the release that matches lean-toolchain. CI fetches Mathlib's prebuilt build (`lake exe cache get`) before
`lake build`, so Mathlib itself is never compiled here. Bumping it means bumping lean-toolchain to the same release. -/

require mathlib from git "https://github.com/leanprover-community/mathlib4" @ "v4.21.0"

package mbqc where
  leanOptions := #[⟨`autoImplicit, false⟩]

@[default_target]
lean_lib MBQC

/-- Reads J/CZ instruction streams on stdin and prints N E M per line (the differential check). -/
lean_exe mbqc_counts where
  root := `Main
