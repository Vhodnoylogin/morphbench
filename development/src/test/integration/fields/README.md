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

- `eys.py` applies a mirrored gain, splits an axis region and computes a radial taper, exports each sibling project, and replays the recipes. With `--build` it runs three group builds per family and compares the output of a fourth, single-project build byte for byte with the group-built overlay, including UV data. It compares both neutral endpoint NIFs byte for byte, checks the edited TRIP against surviving source indices and applies the radial slider alone at 45% and 100%. The per-component tolerance is 0.0002 game units.
- `sdk.py` runs a plugin in its own iframe for all twelve catalogue entries. It checks sparse offsets, a half-size vector, the untouched neighbour, the other preview and the main scene. It compares signed snapshots, verifies resets and replays the exported recipes in Python. For the stock test inputs the forearm fields contain 1,006, 864 and 858 nonzero offsets respectively. Exact zeros are excluded. Very small nonzero offsets matter.
- `studio.py` picks a vertex on an actual model, edits one vector at coefficient zero and compares the downloaded TRI with the Python encoding. It then tests split reconstruction and radial edits on the pre-Zap source. With `--build` it installs the downloaded overlay in the private copy, builds it, reopens the recipe and checks each weight in a new browser session. The background-build action uses the same preset. The downloaded NIF and TRI bytes must match the group-built files. The reference 3BA body goes from 18,436 source vertices to 16,277 surviving vertices. `--pictures` is optional and for local clothed-model review only.

The reference counts describe these inputs. A changed project or preset can legitimately have different counts. These checks measure field and geometry agreement, without testing in-game animation or contact.
