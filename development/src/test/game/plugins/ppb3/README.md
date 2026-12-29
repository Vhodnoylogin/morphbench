# PPB 3 measurements in Skyrim VR

This test directory contains an optional, private actor observer for
[Precision Physic Bodies 3.0.0](https://github.com/Telord72612/Precision-Physic-Bodies/tree/7cd6f23075cc5ade981e73fce4fee007d1a3bc1e).
The application needs none of the test plugins. The observer requests PPBT 1,
checks build 20112 and reads the NPC shapes. It never requests PPBWC, writes
a shape or controls the actor. Do not install it as a normal gameplay mod.

## Build the observer

Use the x64 Skyrim Autotest 0.6.0 actor SDK. Include the directory containing
the matching upstream `src/PpbTouchAPI.h` in the local toolchain. Supply a
fresh SDK output directory and a separate manifest directory.

* Without the optional header the observer uses the public PPBT calls and
  reads the corresponding Havok list children. This is sufficient for the
  werewolf series. Both the PPBT interface and actual physical objects are
  needed. `ReadCapsule` already returns game units.
* To test animated human capsules, create a private include file
  `MorphBenchDriveTest.h` containing `#define MORPHBENCH_PPB3_INPUT 1`.
  This build additionally observes the input to the existing PPB pre-drive
  chain. It checks the VR runtime (1.4.15), PPBT version and PPB as the next
  handler. A missing chain or pose disqualifies the input. The callback
  copies values for the two armed references and forwards the original call.
  It does not obtain a final render pose. Keep this build in the test profile.

```text
python -IB plugin.py build <project> --toolchain <actor-toolchain> --output <build> --test
python -IB plugin.py prepare <project> --edition vr --target <runtime-ref> --dll <build>/MorphBenchPPB.dll --module <PPB.dll> --output <prepared>
python -IB scenario.py --index 0x07 --realm 0x06 --samples 24 > scenario.json
```

Supply actual full indices and save JSON as UTF-8. The example uses six
masters before Realm of Lorkhan and the test ESP. The two references are
`900` and `901`. Their NPC bases are `806` and `807` respectively. Resolve
both references before moving either. Match actor, base, cell, handle and
lifecycle epoch before comparing data.

## Private setup

* Use the [human fixture](../../fixtures/human-collider-witness/README.md)
  for the human series. Add both test races to a copy of
  `PPB_Skeletons_Added_Race.ini` under
  `[Actors\Character\Character Assets Female\PPB\skeleton_female.nif]`
  on separate lines `race = test_MBHuman_controlRace` and
  `race = test_MBHuman_markerRace`. Both must use PPB's human_F layout.
  Keep their bases separate. The older left-thigh marker is unused.
* For clothed actors use the matching Skyrim VR assets from the local game.
  Place copies of `meshes/clothes/minerclothes/minerclothesf_{0,1}.nif`
  at the private fixture paths `meshes/test_morphbench_human/body/femalebody_{0,1}.nif`.
  Leave FaceGen untouched. A pilot with borrowed FaceGeom and FaceTint under
  the new IDs crashed during loading. These tests do not qualify face textures
  or shading. Never modify the game archives.
* For the separate werewolf series run
  `python -IB mirror_fixture.py <Skyrim.esm> <private-output>` and use
  `scenario.py --mirror`. Replace the human ESP with the generated test ESP.
  It uses the local game's QASmoke cell and the werewolf template. The
  original master stays unchanged. Resolve actual names, including
  `NPC R Foot [Lft ]` on this rig.
* Use a disposable profile with the required VR dependencies. The measured
  setup included Engine Fixes VR with matching root files, XP32, RaceMenu VR,
  PLANCK 0.8.3, HIGGS 1.10.10, VR Havok Exit, PPB DLL and ESP, a VR driver
  provided by Autotest and a new game in Realm of Lorkhan. Pin the winning
  loose data including both skeletons, rules, DLLs, plugins and their order.
  Use the SDK fragment once and add SkyrimWorldObserver for the loaded
  reference check. The measured scenarios also had one Geometry inventory
  request per actor immediately after that check.
* Validate the configuration and scenario before running. Use the shared
  Launch Queue via a single managed run per case. Never repeat a move or push
  on timeout. Verify exit, restoration, ticket closure and unchanged saves.
  Clean up private materials only after completing the comparisons.

## Reproduce the comparison

Use the bundled MorphBench Python runtime or equivalent dependencies. Give
the local configuration the PyNifly root when needed. Run the following from
this directory. Always use new output directories.

```text
python -IB check_nifs.py <stock-archive.zip> --pynifly <io_scene_nifly>
python -IB variants.py <ppb-data> <skeleton.hkx> <config.json> <inputs>
python -IB variants.py <ppb-data> <werewolf.hkx> <config.json> <mirror-inputs> --mirror
python -IB evidence.py <result.json> <observations.json>
python -IB compare.py <variant> <observations.json> <skeleton.hkx> <config.json> <ppb-data> <fixture> [<overlays> ...]
python -IB browser.py extended <ppb-data> <skeleton.hkx> <inputs> --pynifly <io_scene_nifly> --measurements <observations.json> --assignments <PPB_Skeletons_Added_Race.ini>
```

* `check_nifs.py` verifies the pinned 3.0.0 archive. It writes private copies,
  changes both ends and the radius of one COM child, then varies one coordinate
  on all writable capsules in a separate copy. It compares every byte against
  an independent expected buffer and reloads the result.
* Use the unchanged PPB folder as the first root. Layer the fixture and the
  matching variant above it both in the game and when running `compare.py`.
  For `extended-off` and `extended-full` also include the `extended` skeleton
  rules. For `rigid` include `follow`. For `mirror-off` include `mirror`.
  For `mirror-stock` omit the mirror overrides entirely.
* `browser.py` uses Playwright from Node and a disposable Chromium profile.
  Supply `--chrome` for a local browser, `--language ru` for Russian and
  `--application` to check an unpacked application. Cases are `sculpt`, `nif`,
  `follow`, `extended` and `mirror`. Omit measurements and assignments to test
  editing before launch. It enters both endpoints and radius, downloads,
  reloads, compares to the CLI-generated files byte for byte and optionally
  checks the active frame's graph, overlay and displayed XYZ values.
* `evidence.py` only accepts a normal exit with successful restoration and
  VFS attestation. It emits observations for local comparison without process
  handles, private paths or queue data. Never put raw observations, game
  assets, test binaries or private profiles into the product archive.
* `compare.py` checks that the saved settings predict the correct writer,
  radius, endpoints and drive, given the game inputs. Use a fresh copy of
  the disk exports. A result includes the rejected alternative models under
  `alternateErrors`. These alternatives use the same poses as the prediction
  and never change the game or the input files.

## Measured on 29 December 2026

Stock PPB.dll SHA-256
`cf71b384209de42d384ec4796ff3e7136741f483356ee6863385a188adc21d9c`.
The baseline human PPB NIF / XP32 HKX have digest prefixes
`ed8c51485a67` / `438730b8c891`, the werewolf pair
`f7383745813d` / `a339e8e43d51`. The numeric NIF export begins
`864ba5188d89`. Each launch checked 36 hashes and seven required absences
in the virtual filesystem. All runs below passed with normal exit, restored
state, unchanged saves and a closed ticket. Earlier pilots and incomplete
readings are excluded.

Each row covers **two NPCs**, each with 25 stable attached samples and three
initial detached readings excluded. Observed knock states included 0, 1, 5
and 6. One measurement is one capsule on one actor in one sample. The initial
human set covers both forearms, both hip children and both upper thighs.
The extended set adds both upper arms, waist, shoulder blades and a further
COM child. The werewolf set covers the first two foot children and first
upper-arm child on each side. The scenarios used the same push strength of
2.5. Separate runs need not have identical poses or timing.

The numbers are maximum absolute errors in Skyrim units. Endpoints use the
larger of two Euclidean errors. Bounds compare the two corners of the world
AABB obtained from Havok with zero extra tolerance. A dash indicates that
the earlier observer did not capture this channel. The pass limits were
0.0001 for local endpoints, 0.00001 for radius and 0.005 for world endpoints,
world reprojection and AABB. These limits are specific to this test cell.

| Case | Autotest run | Measurements | Local | Radius | World | Bounds |
|---|---|---:|---:|---:|---:|---:|
| follow | 20261229-142347-5c718a | 300 | 0.000003152 | 0.000000444 | 0.001023000 | — |
| sculpt | 20261229-142624-1ced14 | 300 | 0.000003457 | 0.000000200 | 0.001012226 | — |
| control | 20261229-142928-1a3835 | 300 | 0.000003325 | 0.000000200 | 0.000995929 | — |
| nif | 20261229-143129-d48ccc | 300 | 0.000003398 | 0.000000235 | 0.001023884 | — |
| rigid | 20261229-143352-4a822c | 300 | 0.000000946 | 0.000000444 | 0.001000050 | — |
| mirror | 20261229-144159-15496c | 300 | 0.000004559 | 0.000000370 | 0.002823271 | 0.002730926 |
| mirror-stock | 20261229-144443-414e5e | 300 | 0.000001433 | 0.000000370 | 0.002913814 | 0.002500881 |
| mirror-off | 20261229-145109-0bf652 | 300 | 0.000002712 | 0.000000370 | 0.002654574 | 0.002871044 |
| extended | 20261229-145742-5c3d20 | 550 | 0.000004179 | 0.000000444 | 0.001013970 | 0.003001899 |
| extended-off | 20261229-150153-cdd435 | 550 | 0.000001421 | 0.000000444 | 0.001007374 | 0.003293266 |
| extended-full | 20261229-150455-0395a8 | 550 | 0.000004331 | 0.000000444 | 0.001018053 | 0.002640925 |

### What distinguishes these cases

* On the human at scale 1.03 the forearm radius was 2.84035. The active
  global edit gave 3.35535 on base 806. Removing just the matching sculpt
  gate restored 2.84035 there. The per-base rule on 807 won in both cases
  with 2.37685. A direct NIF change gave 3.35535 on the right and 2.84035
  on the left of both witnesses.
* In `follow`, a changed upper thigh moved 5.7771 units locally and HipR
  moved 0.2724 (after dividing out scale). In `extended` the edited arm,
  waist and back moved 2.3258, 0.9344 and 0.4443 locally. In `rigid` and
  `extended-off` tracked local displacements were zero while the bodies
  moved in the world. For PelvisWallFrontR the wrong full rotation in mixed
  mode, or wrong mixed rotation in full mode, missed by up to 0.077211.
* On the werewolf at scale 1.13 the two radii of the first foot pair changed
  from 4.5400 to 5.1615. With mirroring disabled the left remained 4.5400.
  Negating X alone for child 1 missed by 62.462328 units. HKX-based mirroring
  kept the local error below 0.00000456.
* 3,450 of 4,050 measurements had PPBT world endpoints. For the other 600,
  PPBT's exact-tag lookup or returned child range did not cover a legacy
  tag. The observer read the physical child, reconstructed its world endpoints
  and separately requested its AABB from Havok. Do not count these reconstructed
  points as independent PPBT measurements. In total, 2,550 measurements had
  engine AABBs. A missing PPBT reading alone cannot establish a missing body.

The predictor uses the saved capsule, the measured scale once and the current
rigid body transform. It does not use measured endpoints to fit its prediction.
BodyFollow uses the preceding local animation track and PelvisFollow uses the
scene rotations at the PPB input. In these series the completed input preceded
the sampling frame by one. The final scene pose is not equivalent to that
input. An earlier diagnostic on the human thigh missed by about 2.96 units
when using scene nodes alone. The tests do not predict the trajectory of a
fall, establish solver contacts or qualify pixel visibility, player PCVR
bodies, PCW or other rigs and builds.
