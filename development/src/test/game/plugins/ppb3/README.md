# PPB 3 VR motion witness

Private Skyrim Autotest actor observer for [PPB 3.0](https://github.com/Telord72612/Precision-Physic-Bodies/tree/7cd6f23075cc5ade981e73fce4fee007d1a3bc1e).
The PPBT version is 1, the accepted build is 20112. The project does not request
PPBWC or alter a collision shape. It compares six named roles at a single
game-thread boundary, including each side of a limb and the two distinct
central hip children. Only the [human fixture](../../fixtures/human-collider-witness/README.md)
in an isolated test profile is intended for use here.

## Build

Use the Skyrim Autotest 0.6.0 plugin SDK and its documented x64 actor toolchain.
Include the pinned upstream `src/PpbTouchAPI.h` directory in the local toolchain.
Use a private SDK output directory and a separate manifest directory.
No game assets, credentials, SDK binaries or machine paths belong in the repository.

```text
python -IB plugin.py build <project> --toolchain <actor-toolchain> --output <build>
python -IB plugin.py prepare <project> --edition vr --target <runtime-ref> --dll <build>/MorphBenchPPB.dll --module <PPB.dll> --output <prepared>
python -IB scenario.py --index 0x07 --realm 0x06 > scenario.json
```

The example indices assume six base masters, Realm of Lorkhan and then
`test_MorphbenchHumanColliders.esp`. Supply real full indices. Refuse unexpected
load order. Match each reference to its base before accepting any observations.

## Private setup

* Add both test races to a copy of `PPB_Skeletons_Added_Race.ini` under
  `[Actors\Character\Character Assets Female\PPB\skeleton_female.nif]` with
  separate `race = test_MBHuman_controlRace` and `race = test_MBHuman_markerRace`
  lines. Verify the resulting family in PPB and the actual choices in VFS.
  This substitutes PPB's human_F skeleton for both historical variants.
  The actor bases stay separate. The older left-thigh marker is not used.
* For dressed actors, use the owner's matching Skyrim VR assets in a private
  overlay. Place both `meshes/clothes/minerclothes/minerclothesf_{0,1}.nif`
  at the witness torso paths `meshes/test_morphbench_human/body/femalebody_{0,1}.nif`.
  For both 00000806 and 00000807 copy template 000C3A3F from Skyrim.esm
  FaceGeom and FaceTint to `test_MorphbenchHumanColliders.esp` in their
  respective folders. Keep the original game archives intact.
* Activate the required VR dependencies, including Engine Fixes VR and its
  matching root files, XP32, RaceMenu VR, PLANCK, HIGGS and the PPB DLL and
  ESP. Pin loose winners including the .hkx, .nif, .txt, .ini files, DLLs,
  both plugins, their order and the modified inputs. Include SkyrimWorldObserver
  for the loaded-reference check. Use the SDK fragment once. To verify clothing,
  add two ordinary Geometry inventory requests after the scene check.
* Validate the config and scenario. Use the shared queue, one managed run
  at a time and a private working directory. Do not trigger a second move or
  push on timeout. Restore and verify the temporary state after each run.

## Interpret

`python -IB evidence.py result.json observations.json` extracts data for a
local comparison only after VFS verification, normal exit, restoration and
unchanged saves. The output intentionally omits credentials, process handles,
private paths and queue data. Discard it after comparing and retaining the
aggregate results. Exclude detached bodies from world checks. The read lock
bounds the Havok traversal. A stable graphics frame does not identify an
animation track, physics substep, pixel, contact or impulse. Slots from PCW
and the VR player are outside this test.
