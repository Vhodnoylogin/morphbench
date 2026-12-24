# Morphbench preset transaction

The design starts from product 45917c5791ed29bc0c41f976930d2c46f55728c6 on develop.
The implementation baseline is 3a64c50d671dc11a48b4ef856788ac8ac2eeae47.
The requirement [morphbench-offline-output-correspondence](../../graph/functional/morphbench-offline-output-correspondence.md)
includes the morphbench-morph-preset-replay obligation. The historical observable contract still names
src/main/mb.py. The corresponding current CLI entry is application/src/mb.py, cmd_workspace.

## Responsibilities

- MorphPreset.matches in application/src/morphbench/workspace.py checks both loaded byte identities, rejecting missing identities. Decode ordered rows only after the source check. Reject duplicate names, malformed pairs and Boolean coefficients.
- SliderState.restore in application/src/morphbench/morphs.py consumes this check through the preset interface. Build a detached replacement. Reject missing morphs, nonfinite numbers, Float32 overflow and nonfinite resulting geometry. The empty vector is a valid neutral replacement. Preserve iteration order for Float32 accumulation. Never merge a preset into the previous vector.
- The facade publishes the complete state once on normal return. Exceptions leave the prior vector owned by the previous session. Snapshot reads cannot expose mutable session fields. Existing set_sliders updates may merge unless replace=True. Preserve public signatures, translation keys, CLI/HTTP and browser representations.
- SessionEdit remains responsible for rolling back a larger batch. Existing host serialization, immutable inputs during validation and stable asset hashing are assumptions.

## Verification before further product edits

AGPK architecture-model.py check and trace inspected mb-stage-sliders.
The [model](mb-preset-1216-model.json) was saved in journal 4a2ec7638c694578f054b4cce479f546df340f6a before native verification.
Lean 4.29.1 checked [terms](mb-preset-1216-proofs.json) for admission, composition, reachable accepted and rejected classes, totality, coverage and a negative control.
State identifiers denote exact ordered snapshots. The two component laws are explicit assumptions.
The [sequence model](mb-preset-1216.smt2) uses opaque entries that stand for exact ordered name/value pairs.
AGPK formal_solver.py proved the implication and detected three mutations recorded in the [receipt](mb-preset-1216-result.json).
The model treats validation outcomes as inputs. It does not prove cryptographic hash correctness, NumPy arithmetic, browser equivalence or live Skyrim behavior.

From the workspace root run

```powershell
python -B Journal/infrastructure/deploy/tools/architecture-model.py verify Journal/projects/skyrim-modding/knowledge/product-architecture/mb-preset-1216-model.json Journal/projects/skyrim-modding/knowledge/product-architecture/mb-preset-1216-proofs.json --lean-binding Local/architecture-lean.json --project-id skyrim-modding
```

The Z3 worker accepts a JSON request with source set to the SMT file text and timeoutMs set to 1500.
To replay the negative controls, independently substitute nifMatches for the conjunction in the ready equation, candidate for prior in the false branch, or (seq.++ prior candidate) for candidate in the true branch.

## Next checks

Compare accepted and rejected states with the baseline on valid, empty, wrong-source, duplicate, unknown and overflowing inputs.
Compare the ordered values, exact Float32 bytes and exception classes. Exercise existing browser, workspace and facade tests.
Full Workflow 4 admission needs independent owner authority and a supported executable oracle for the selected contract. No delivery or release conclusion follows from these proofs.
