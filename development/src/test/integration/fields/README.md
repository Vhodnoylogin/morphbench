# Local morph field checks

The standard suite covers the math, file validation, HTTP workspaces and SDK transactions with synthetic data. The scripts here also exercise real meshes, a browser and the Windows BodySlide CLI. They are opt-in. Use your own licensed files in a disposable directory, outside the game and MO2. Do not commit meshes, extracted offsets, generated projects or browser profiles.

## Inputs

- Python with NumPy, the MorphBench runtime and its matching PyNifly. For the browser checks install Node and Playwright with Chromium or pass `--chrome` with the path to Chrome. Point TEMP, TMP and TMPDIR at your disposable directory.
- `library` is a private copy of `CalienteTools/BodySlide` with BodySlide 6.2.0 and its original resources. The build helper checks the executable against SHA-256 `356a6b79de9efe5ecbf5cad136193dd1f29ef21e5b7976f7981c889139445a3a`, checks the selected XRC and image hashes and writes private settings. The group control includes all slider sets and groups. The integrated build includes just the requested project.
- Edited projects also require the original OutfitStudio.exe (SHA-256 'eebefe8c59df08fe51e3452a0ef1c7d8533f05372e5d57eb6ea7913e016cfca4') and its resources, including the two SSE skeleton references. Get both programs from the [6.2.0 release](https://github.com/ousnius/BodySlide-and-Outfit-Studio/releases/tag/v6.2.0). No executable, reference skeleton or Studio plugin ships in MorphBench. The fixed private automation adds one project, imports sparse deltas and asks Studio to save. Tests reopen the saved project, build by group and compare the result to the independent exact-name build. A zero exit code is insufficient evidence of an edit.
- Include the NeverNude sources for **HIMBO Body - Vanilla High Poly Nevernude**, **CBBE NeverNude** and **CBBE 3BBB Amazing NeverNude**. Include the OSD links to the ordinary body data as well as the clothing data. Use the NeverNude 3BA 2.48 OSP with the matching body OSD. Leave the underwear on and retain the default hidden Zap.
- Generate the ten-channel [Earn Your Shape projects](https://github.com/Vhodnoylogin/earn-your-shape/tree/66b6dd12db6c64d8350a3bd8df2c674ef431bb0d/development/earn-your-shape/tools/bodyslide) locally using their `prepare.py` for each family. Merge only the resulting BodySlide data into your private library. Look for `SliderSets/EYS-{himbo,cbbe,3ba}.osp`, groups `EYS HIMBO`, `EYS CBBE` and `EYS 3BA`. Keep the zero presets `HIMBO Zero for OBody` and `- Zeroed Sliders -`. Start without any MorphBench overlays.
- `catalog` contains six subdirectories named `stock-himbo`, `stock-cbbe`, `stock-3ba`, `eys-himbo`, `eys-cbbe` and `eys-3ba`. Each has one complete endpoint pair with a shared TRI under `meshes/actors/character/character assets`. Use the original and EYS builds with Build Morphs. Retain the BODYTRI relationships.

## Run

From this directory, substitute the input paths. Use a new destination for `eys.py`. To exercise a packaged candidate append `--app <extracted-app> --pynifly <launcher/vendor/io_scene_nifly>` and set `MORPHBENCH_RUNTIME_HOME` to its launcher directory. Use a Python interpreter with assertions enabled.

```powershell
python -B eys.py $library $destination --build
python -B sdk.py $catalog --chrome $chrome
foreach ($family in 'himbo','cbbe','3ba') {
    python -B studio.py $catalog $library --family $family --chrome $chrome --build
    if ($LASTEXITCODE) { throw $family }
}
```

- `eys.py` expects ten EYS sliders per body by default. Pass `--eys-channels 22` for the separate EYS morph-range inputs (generator `23ac893`). It checks the input count and every output name at both weights. It applies a mirrored gain, splits an axis region and computes a radial taper, exports each sibling project, and replays the recipes. With `--build` it runs three group builds per family and compares the output of a fourth, single-project build byte for byte with the group-built overlay, including UV data. It compares both neutral endpoint NIFs byte for byte, checks the edited TRIP against surviving source indices and applies the radial slider alone at 45% and 100%. The per-component tolerance is 0.0002 game units.
- `sdk.py` runs a plugin in its own iframe for all twelve catalogue entries. It checks sparse offsets, a half-size vector, the untouched neighbour, the other preview and the main scene. It compares signed snapshots, verifies resets and replays the exported recipes in Python. For the stock test inputs the forearm fields contain 1,006, 864 and 858 nonzero offsets respectively. Exact zeros are excluded. Very small nonzero offsets matter.
- `studio.py` picks a vertex on an actual model, edits one vector at coefficient zero and compares the downloaded TRI with the Python encoding. It then tests split reconstruction and radial edits on the pre-Zap source. With `--build` it installs the downloaded overlay in the private copy, builds it, reopens the recipe and checks each weight in a new browser session. The background-build action uses the same preset. The downloaded NIF and TRI bytes must match the group-built files. The reference 3BA body goes from 18,436 source vertices to 16,277 surviving vertices. `--pictures` is optional and for local clothed-model review only.

The reference counts describe these inputs. A changed project or preset can legitimately have different counts. These checks measure field and geometry agreement, without testing in-game animation or contact.

## Why the final TRI and skeleton edits stay local

Use an isolated copy of the verified Windows 6.2.0 tools, separate output files and a
fresh configuration. Record SHA-256 before and after. The checks below used the Nexus
archive `f3c1ab6a6dd9d544bb0dfdc12f62cd5c89ffaf8994849ba6fd3a2a0fd994032d`.
They require no mouse input, game, MCP session or installation in a profile.
To repeat the three body controls and four standalone skeleton checks, use
the stock entries above and point `$actors` at a local XP32 `meshes/actors`
directory containing the character, canine and werewolf skeletons.

```powershell
python -IB outfit_automation.py $library $catalog $actors
```

The test runs both a no-edit export and a sign change. It compares each output
to the intended field, counts missing nonzero rows and checks the UV tail
separately. It expects the documented losses with this specific Studio build.
Remeasure that baseline before changing the dependency. Skeleton comparisons
use a private copy of the input as the reference. The test also checks both
exit codes and the exported block data after attempts to edit the pelvis and
add a new node. The face and alternate-reference controls below are separate.

1. In `Automations/Transfer.xml` use an `AutomationScript` named `Transfer` with
   active steps. Run `OutfitStudio.exe --automation Transfer`. In a copy of the
   HIMBO project, `NegateSlider` on `ArmsFore` reversed all 1,006 nonzero XYZ
   entries. A missing name could also exit with code zero. Check the actual values.
   The production [transfer](../../../main/application/morphbench/morphs/outfit_project.py)
   uses `AddProject`, `ImportSliderData` and `SaveProject`. An OSD probe changed only
   vertex 5496 and added a named field. Reopen both the OSP links and OSD data.
2. For the **no-edit control**, use `ImportFile` on the built NIF with
   `TRISliders=false`, `ImportSliderData` on its TRI, then `ExportFile` with
   `WithRef=true` to a new TRI. Use `HeadTri=true` for face files. Do not run a
   slider operation. Match sparse records by shape, field and original vertex.
   Compare each signed component times its float32 scale. Count a lost nonzero
   row only if the source vector was nonzero. Compare UV channels separately.

| Body and included clothing | XYZ fields changed / total | Lost nonzero rows | UV fields changed | Largest absolute XYZ difference |
| --- | ---: | ---: | ---: | ---: |
| HIMBO | 186 / 188 | 570 | 0 | 0.000346184 |
| CBBE | 248 / 258 | 284 | 1 | 0.000343342 |
| 3BA | 306 / 352 | 161 | 1 | 0.000343323 |

For CBBE, `ForearmSize` retained 858 of the original 864 nonzero entries. The
SE face test could negate `Aah`. The no-edit control also changed all 44
difference fields when decoded. These are observations for this import/export
path. The [TRI tests](../../unit/test_tri_patch.py) instead check exact byte
preservation outside requested XYZ words, including explicit zero rows.

3. For a standalone skeleton, import and export with its own NIF as the skeleton
   reference. Compare nodes by block number, local transform, parent and attached
   collision data. XP32 male, female, wolf and werewolf round trips preserved
   the decoded blocks (764, 870, 254, 490). With a human reference, 15 wolf
   and 38 werewolf node transforms differed. With the matching reference,
   `EditBone` could not change the reference pelvis and `AddCustomBone` did
   not persist the requested new node. Changing a skin binding is a different
   operation. See the [6.2.0 bone commands](https://github.com/ousnius/BodySlide-and-Outfit-Studio/blob/v6.2.0/src/project/AutomationRunnerBones.cpp).
4. Repeat [local pose controls](../test_skeleton_nodes.py) on a copy, rebuilding
   world matrices from parent and local matrices independently. Apply a translation
   (2.5, −1.25, 0.5), XYZ turn (11, −3, 13) degrees and scale 1.03 to each selected
   pelvis (Canine_Pelvis on the wolf, NPC Pelvis [Pelv] otherwise). The four files contained 1,639 nodes. The largest world position
   component error was below 0.000017 game units and all 375 bhk blocks stayed byte-identical.
   Reflections are excluded from rotation edits. This checks the NIF, without
   asserting what animation or the physics solver will do after loading it.

### Migration control

With the same local inputs, replay an old study with a brush, mix or smoothing in
0.13.0 and run [the converter](../../../../tools/convert_013_recipe.py). For a
finished body compare the entire float32 field, including omitted rows. For a
project replay the replacement operations, rebuild the overlay using the same
title and compare all ZIP members. The EYS test yielded identical archives
for HIMBO (7 edited fields), CBBE (8) and 3BA (8). Never commit those recipes
or generated models.
