# Morphbench architecture and provenance

See the [native module plan](native-modules.md) for the C++ package layout,
responsibilities and dependency direction.

The [product graph](graph/graph-snapshot.json) and [change fragments](graph/fragments/)
are the original JSON from Morphbench commit `64307d637ba13598a3d4b8009132aca754f83a90`,
formerly `docs/development/graph-snapshot.json` and `docs/development/graph/`.
The external endpoint `morphbench` identifies this product. References to other projects
and open issues describe that snapshot. They are historical observations.

The Morphbench contracts and verification inputs come from the Skyrim Modding Journal,
commit `86429109a2cf0f90bdb57077c290d083ad23fb6b`, under
`projects/skyrim-modding/knowledge/`. Original subdirectory names and filenames are
retained under [graph](graph/) and [verification](verification/). Only Markdown links
were adjusted. Contract JSON and the preset graph extension are under graph.
Executable model inputs, proof terms and solver controls are under verification.
Historical source locators, commit IDs and hashes in JSON refer to their original trees.

| Historical checkout path | Current location |
|---|---|
| application/src | [Application](../development/src/main/application/) |
| application/src/docs, README and changelogs | [Manuals](../development/docs/application/) |
| launcher/src | [Host](../development/src/main/launcher/) |
| application/tests and tests | [Tests](../development/src/test/) |
| release-build | [Build tools](../development/tools/release-build/) |

## Decisions and evidence

- [Offline output correspondence](graph/functional/morphbench-offline-output-correspondence.md)
  covers file identity and output boundaries. See also [implementation contracts](../development/docs/design.md).
- Decision `3373098153514000001` led to [atomic preset restoration](graph/functional/morphbench-preset-w4.md)
  in `7a8ef16`. Decision `3373098153514000003` retained both isolated package and native
  imports in `ede6de2`. A missing package sibling must fail without picking up an unrelated
  top-level helper. See the [graph extension](graph/product-architecture/morphbench-preset-w4-graph.json).
- [Initial model](verification/product-architecture/mb-preset-1216.md) and
  [R3 model](verification/product-architecture/morphbench-preset-w4-r3.json) describe different
  revisions. Lean 4.29.1 declarations and proof configuration are embedded in model JSON,
  with [proof terms](verification/product-architecture/morphbench-preset-w4-r3-proofs.json)
  and separate SMT-LIB inputs. These concern abstract transitions. Run the
  [product tests](../development/src/test/README.md) to check implementation behavior.
- The [name membership model](verification/product-architecture/morphbench-name-membership-w4.json)
  records proposal `3373098153514000006`. The implementation now reads the current shape
  dictionaries for membership and counts. For short queries it intersects each large
  dictionary with the requested names before validation. Public enumeration stays sorted. Custom name
  views, request order, duplicate missing names and error precedence are covered by
  [the morph tests](../development/src/test/unit/test_morphs.py).
