# formal/: Lean 4.35 theorems checked with DeepMind's comparator

A second Lake project, separate from `lean/` because it needs a newer toolchain: Lean v4.35.0 with Mathlib, Physlib
and [google-deepmind/formal-quantum-computation](https://github.com/google-deepmind/formal-quantum-computation)
(which provides `lake comparator`), all pinned in `lakefile.toml` and `lake-manifest.json`. It follows that repository's
three libraries:

| Library | What it is | Who reads it |
| --- | --- | --- |
| `MBQCSpec/` | The definitions the statements use | A person, on the `def.op1.*` nodes |
| `MBQCChallenges/` | Frozen statements with `sorry` holes, and a Comparator configuration each (`ChallengeJsons/`) | A person, on the theorem's node |
| `MBQCDiscoveries/` | Solutions and proofs | Nobody: `lean/comparator` checks them |

## What is here

The OP1 deliverable, `GraphState.ClusterFromHexagonal` (node `op1.cluster_from_hexagonal`): the a × b square cluster
state from a hole-free convex hexagonal-lattice patch of at most 4ab sites, and the six definitions it rests on
(`def.op1.*`). Copied unchanged from doe-genesis-ai-quantum at commit `fb9e897`,
`thrusts/2-theorem-transfer/formal-lean/OP1_Core_Theorem_Hexagonal_4ab/`. That folder also has the review checklist,
the baselines and fairness notes, the literature audit and the stabilizer-tableau cross-checks.

## How it is checked

The theorem node runs `lean/comparator` (see `checks/lean/comparator.py`): it builds the project, requires
`#print axioms` to list only `propext`, `Quot.sound` and `Classical.choice` for each listed theorem, checks the node's
`facts` by `rfl` (here `cost a b = 4 * a * b`, which makes the bound 4ab), and runs `lake comparator` on the challenge's
configuration. A pass grants **proved**; faithfulness comes only from a person's review of the definition and theorem
nodes, each of which quotes the exact Lean it covers (`tests/test_op1_nodes.py` keeps the quotes in step with the files).

By hand:

```bash
cd formal
lake exe cache get
lake build MBQCSpec MBQCChallenges MBQCDiscoveries.Universality.ClusterFromHexagonal
lake comparator --config MBQCChallenges/ChallengeJsons/Universality/ClusterFromHexagonal.json   # add --inadvisably-no-sandbox without bwrap
```

## Another proof of the same statement

A theorem node can carry several proofs of its frozen statement, each checked on its own:

1. Write the proof as a new module, for example
   `MBQCDiscoveries/Universality/ClusterFromHexagonalProof2.lean` (with any helper files under a folder of the same
   name). It must declare the challenge's names (`GraphState.ClusterFromHexagonal.cost`, `protocol`, `out`, `convex`,
   `size`, `correctness`), so it never imports another solution.
2. Add a second `lean/comparator` check to the node with `solution` set to that module and a one-line `approach`;
   dagtool names it `lean-2` (then `lean-3`, ...). Keep the same `config` and `facts`.
3. List the new files in the node's `code:`.

```yaml
checks:
- test: lean/comparator
  params: {config: MBQCChallenges/ChallengeJsons/Universality/ClusterFromHexagonal.json, facts: [...]}
- test: lean/comparator
  params:
    config: MBQCChallenges/ChallengeJsons/Universality/ClusterFromHexagonal.json
    solution: MBQCDiscoveries.Universality.ClusterFromHexagonalProof2
    approach: one line on how this proof differs
    facts: ["∀ a b : ℕ, GraphState.ClusterFromHexagonal.cost a b = 4 * a * b"]
```

The comparator holds every proof to the identical frozen statement. The holes (`cost`, `protocol`, `out`) may be
filled differently, so a second proof can be a different construction; the `facts` keep its `cost` at 4ab. The site
lists each proof under the theorem, with its file and whether it passes.

## Adding a theorem

Add its spec to `MBQCSpec/`, its frozen statement and configuration to `MBQCChallenges/`, and its proof to
`MBQCDiscoveries/`; then a theorem node with a `lean/comparator` check, every file of the project in `code:`, and a
definition node per new definition, each quoting its Lean as the existing ones do.
