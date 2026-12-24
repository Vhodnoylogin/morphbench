# Morphbench W4 review for ordered preset replay

Review scope is the next internal refactoring of the existing offline morph preset path on develop. The reference product tree is 45917c5791ed29bc0c41f976930d2c46f55728c6, implementation 3a64c50d671dc11a48b4ef856788ac8ac2eeae47. The merge db368ed86be794f9d2a0975cf9d16499702d5059 preserved all non-graph bytes of the GitHub Application candidate 0e8c3edeeabfbe3b4e034f6a169b5c375a9610a0. Main is reserved for prepared releases. This decision authorizes no new features, publication or release claim.

## morphbench-preset-atomicity

Preserve the [existing offline contract](morphbench-offline-output-correspondence.md) for restoring an ordered slider preset. The original contract used the old CLI path. The current entry points are given in the [observable](morphbench-preset-w4.json). Compare both SHA-256 values against the identities captured when the NIF and TRI were loaded. Do not use a pathname or reread potentially replaced files. A missing identity, mismatched source object or unrecognized field fails the exact source check.

The admitted input is an ordered list of distinct two-element lists. The first element is a known slider name and the second is a number of exact Python type int or float. Boolean values, strings, malformed pairs, duplicate names, unknown names, non-finite values, overflow on conversion to Float32 or non-finite deformed coordinates must fail. Preserve source error precedence and existing translated errors. Zero removes a coefficient. Preserve the remaining order and non-rounded coefficient values. Empty and all-zero vectors reset the preview. Do not change the semantics of ordinary partial set_sliders edits.

Any failure preserves the previously visible vector and coordinates. Success replaces the entire vector. Order is observable because Float32 addition is not associative. Equal key/value sets in a different order must undergo the same geometry checks. Use the existing clipping rule for vertex indices beyond the shape. Public reads return independent snapshots. No writes to source assets, accepted geometry or sibling sessions.

## morphbench-preset-transaction-contract

The logical modules below describe ownership within existing files. No class is a new user-facing API.

| Owner | Input and guarantee | Planned boundary |
|---|---|---|
| Preset input | Loaded identities, supplied identity and raw rows. Compare identities and decode rows in order. | MorphPreset.matches, MorphPreset.values and WorkspaceMixin.morph_restore in application/src/morphbench/workspace.py |
| Vector | Validate a detached candidate against the immutable model and morph set. Pick the entire old or new snapshot once. | SliderState.stage, SliderState.restore and select_preset_state in application/src/morphbench/morphs.py |
| Facade | Publish only a successfully staged snapshot. Preserve replace and merge semantics, error types and session isolation. | MorphBench.set_sliders and MorphBench._restore_preset in application/src/morphbench/api.py |

The selector consumes NIF match, TRI match and complete vector validity in that order, followed by prior and candidate snapshots. Only the natural-number flag 1 passes. Other codes fail closed. Production callers supply normalized flags. Integrity of hashes, correct construction of these flags, error translation, ordered Float32 evaluation, complete isolation of staged edits and serialized access are correspondence obligations. Validation may short-circuit on rejection. The selector must govern production state selection. An unused helper written solely to satisfy the tests is unacceptable.

Preserve the public call signatures, JSON shapes, existing workspace recipe and session format. Source topology and the planned calls are in [the W4 model](../../verification/product-architecture/morphbench-preset-w4.json). The earlier Boolean [design](../../verification/product-architecture/mb-preset-1216.md) is complementary. This specification takes precedence for exact function allocation. In particular the workspace checks the source before invoking the facade. The vector owner does not import the workspace.

## morphbench-preset-transaction-check

1. Prove that either the prior or the replacement snapshot is returned for every admitted input. Include a feasible denial and an accepted neutral reset. Drop the selection contract to demonstrate a stale TRI substitution. Compare the positive and defective SMT terms to the independently stated observable.
2. Use the exact top-level selector in two W4 tests under tests/. The integer oracle uses opaque snapshot identifiers. The structured oracle uses the ordered representatives [], [["Up",1]] and [["Wide",-1],["Tip",2]]. Their lengths 0, 1, 2 give unique codes only in this registry. W4 compares every typed field as well. Each oracle covers all eight binary flag triples, neutral reset, refused reset, initial empty state and a noncanonical TRI flag. Every case must kill its corresponding mutation at the expected assertion. The model does not infer arbitrary vector equality from equal lengths.
3. On the exact implementation compare with the baseline using application/tests/test_facade.py, test_morphs.py, test_workspace_integration.py, test_web.py and test_addon_integration.py plus the complete application/tests/run.py suite. Compare names, order, exact coefficient values and Float32 coordinate bytes per shape. Include fractional values, equal-length distinct snapshots, reordered sums, an overflowing second operation, independently wrong NIF and TRI, missing assets, malformed and duplicate rows, unknown sliders, empty replacement, repeated replay, caller aliasing and failure later in a workspace batch. Verify success and rejection through the CLI, HTTP and browser paths and preserve working files. Retain observed failures and platform skips.
4. Review exact source coverage, local developer and critic receipts and independent primary review before finish. An accepted design is not executable evidence. No new product code or managed test file belongs in this approval commit.

## Compatibility envelope

| Existing responsibility | Preserved observable and review boundary |
|---|---|
| NIF/TRI and CLI | BODYTRI lookup, explicit selection, clipping, raw coefficients and CLI JSON output. CLAW and Skyrim Autotest depend on the offline interface. |
| Havok, FSMP and CBPC | Keep capsule ownership, separate NIF output, unchanged source spans and weight interpolation. Existing tests are regression evidence only. |
| Physics evidence | Preserve source hashes, coordinate frames, selected rest pose and optional trace attribution. Geometry does not establish runtime registration, contact or solver motion. |
| Plugin API 1 | Preserve independent handles, paired preview rollback, scoped exports and archive limits. Do not change CLAW or VRIF provider pins. |
| Application and Launcher | Preserve Launcher v3 ABI and host protocol, flat and structured layouts, settings, plugins and user files. Keep launcher/src, application/src and release-build separate. |
| Project records | Keep reproducible evidence on the exact tested revision. Existing historical results remain bound to their original source. |

Unchanged areas above are regression boundaries, not new implementation authority. No changes to native hosts, wrappers, release scripts, adapters of other products, additional features or runtime behavior are covered. A different implementation scope, updated proof assumptions or an unrelated requirement needs its own review.
