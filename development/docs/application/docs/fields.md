# Compare morphs and edit a TRI copy

[Русский](fields.ru.md) · [Command line](cli.md) · [Plugin SDK](addons.md)

A field is the XYZ displacement of each vertex on **one shape** at slider value +1, before skinning. A negative value reverses that same displacement. A slider can drive different fields on the body and on each garment.

## Choose the right mesh

Open **Morphs → Sliders → Compare morphs and edit TRI** in the running application. A saved static page has no local editor service.

Use **Outfit Studio** to sculpt, paint masks, mix or smooth sliders and author projects. Use **BodySlide** to apply presets and build meshes. MorphBench compares results on a linked pair, checks topology and supports precise corrections on the original TRI grid. Both external tools are optional for reading and patching a built TRI.

| Source | What the indices refer to | Output |
| --- | --- | --- |
| Open NIF and TRI | The mesh as built, including any vertex removal | A separate TRI and a JSON recipe |
| BodySlide project | The source NIF before Zap removes vertices | A recipe, a project ZIP and an optional verified mesh ZIP |

For a project, choose **Source**, supply a `CalienteTools/BodySlide` directory per line and use **Find projects**. The first directory containing each required relative path wins. In MO2 use the active Data tree. Select the exact project inside its OSP. Keep the original NIF and all contributing OSD files installed.

A recipe pins the input files by SHA-256, names, shape blocks, positions and indexed triangles. Use **Load recipe** after opening the same inputs. A change in model, topology or basis rejects the replay. A built TRI cannot recover vertices removed from the source. For example, our 3BA NeverNude project has 18,436 body vertices and the default build has 16,277. The editor keeps source indices through the cut. A missing matching weight in built mode leaves just one weight available.

## Correct a single vertex

1. Select a shape and an existing XYZ slider. Choose **TRI vertex**. Enter its zero-based index, or use **Pick on model** and click either view. The marker identifies the nearest corner of the frontmost hit triangle of the selected shape in screen space. Other shapes are ignored.
2. Edit X, Y and Z at +1. The comparison coefficient can be zero, negative or positive and does not change these inputs. **Apply edit** commits this vertex. Repeat for other vertices, undo or save a recipe.
3. **Save TRI copy** writes a separate file. MorphBench retains the original signed 16-bit step per field, vertex order, UV data and other fields. It appends an entry when a previously absent body vertex moves. It reports the largest rounding error and rejects overflow, a nonzero input rounding to zero, a wholly unchanged result or a changed input file.

This covers existing body TRIP fields and supported full difference morphs in single-shape FRTRI003 files. A built TRI cannot restore vertices removed by Zap. Use the source project to add a slider. A new BodySlide build may replace the TRI.

## Reduce the effect around an elbow

1. Select **HIMBO Body - Vanilla High Poly Nevernude**, shape `HIMBO - Body HP` and slider `ArmsFore`. On CBBE or 3BA, try `ForearmSize` on the main shape. Compare +1 and −0.5 at weights 0 and 100. Orbit either view and zoom with the wheel.
2. Expand **Limb axis**. Pick a point above and below the elbow, enable the axis and adjust the radius and falloff. Mirror across X = 0 to include both arms. The axis stays in the unposed source mesh at both weights.
3. Choose **Local gain** and set the amount to `-0.26`. Where the mask is 1, the edited displacement is 74% of the original. The rest blends towards 100%. This is a local adjustment to the field. The comparison coefficient controls how much of that field you see. Try the vector overlay and the magnitude and difference maps.
4. Check the affected parts. **Edit all shapes with this slider** applies the same spatial rule independently to each matching shape. Vertex indices are never shared across parts. Check the clothing visually for intersections. Choose **Apply edit** to commit the preview to the working copy. Undo and redo operate on complete edits. Save the recipe before switching source.
5. Check triangle warnings, join displacement and section lengths. Join detection uses the neck, wrist and ankle locations of a typical Skyrim body. For other proportions inspect all open boundaries. Coincident UV splits share a boundary test but retain their own vertex numbers.

A section sums all segments inside its radius. An asterisk marks an empty or open cut. Select a small enough radius to isolate one limb and check the drawn contour before treating its length as a circumference. Triangle orientation is compared with the reference. These measurements do not simulate collisions or a character animation.

## Adjust the field along an axis

Let `M` be the final mask between 0 and 1 and `D` the effective field at this step. A new target leaves the original in place.

| Operation | Result |
| --- | --- |
| Gain | `D × (1 + M × amount)` |
| Split | Two new fields `M × D` and `D − M × D` |
| Radial | Multiply the vector perpendicular to the axis by `M × amount`. Negative amounts narrow the limb. This creates a named field in a project or adjusts an existing field in a TRI. |

**Split** is available in a source project. Select one half and **Compare both halves together** to check reconstruction. Set equal coefficients on the two new sliders in the preset and keep the original at zero.

## Build and verify

[Tool requirements and setup](install-layout.md) depend on the operation. Building edited fields requires both programs.

**Project ZIP** requires the original 64-bit Outfit Studio 6.2.0 and its resources. Include its installation directory in **Source**. MorphBench passes the calculated offsets to Outfit Studio through XML automation, then checks the saved shape links, slider flags and loaded XYZ values. The overlay uses the original mesh and retains the edited float32 values before BodySlide filtering. Give it a unique name and keep the original project installed. UV, Zap and inverted channels stay reserved.

**Build & verify → Build in background** runs the original [BodySlide 6.2.0](https://github.com/ousnius/BodySlide-and-Outfit-Studio/releases/tag/v6.2.0) Windows CLI. Include the folder with `BodySlide.exe` and `res` in the source list. Use trusted local projects. Select the preset under **Source** or leave **Project defaults**. The trial coefficient does not set the build weight. Save the recipe before switching projects. The preset belongs to the build and can be changed without changing the recipe.

1. Apply the edits. MorphBench copies the selected inputs and verified tool resources to a temporary directory, creates private settings and runs one named project on a separate Windows desktop. BodySlide still creates its own windows. No desktop switch, input automation or MO2 installation is required.
2. MorphBench reads both NIFs, their BODYTRI links and the shared TRI. It checks the oriented triangles, surviving vertex positions within 0.001 game units, and every predicted XYZ field after rounding. It verifies no animation or in-game contact here. A missing file, a timeout or a mismatch prevents the download.
3. **Download NIF + TRI ZIP** gives a local `meshes` overlay. Install this separately if desired. It includes generated meshes. Check the authors' terms before sharing derived content.

The background builder targets Skyrim weight pairs with Build Morphs. It uses the specified preset, including linked zaps and toggles. The big zap applies to both endpoints. It does not import personal build history or automatically conform add-ons. Use **Check an existing NIF instead** for a manual build. Select the matching project and preset, then check each endpoint under `meshes`. This checks the edited fields with an absolute tolerance of 0.0002 per component.

**Field precision** affects the selected slider in both views. **Original OSD** keeps source values for edits and split checks. **Loaded by BodySlide** zeros each component smaller than 0.0001 in magnitude. **Encoded in TRI** also removes zapped rows and truncates values to signed integers using the largest surviving absolute component divided by 32767. Every field rounds separately, so two split halves may no longer sum exactly. These choices do not remove small displacements from an existing TRI.

## Python and CLI

From the application directory with the runtime configured, or from the source application with the documented dependencies, run the following in PowerShell 7. Replace the paths with local inputs. Output files must be new.

```powershell
$bs = "D:\Example\CalienteTools\BodySlide"
python mb.py fields --body-slide $bs --json
python mb.py fields --body-slide $bs --presets --json
python mb.py fields --body-slide $bs --osp HIMBO.osp --project "HIMBO Body - Vanilla High Poly Nevernude" --preset "HIMBO.xml?HIMBO Chonky" --recipe elbow.json --shape "HIMBO - Body HP" --morph ArmsFore --field-precision trip --build-zip meshes.zip --json
python mb.py fields "D:\Example\meshes\body_1.nif" --tri "D:\Example\meshes\body.tri" --shape CBBE --morph ForearmSize --amount -0.5 --sparse --json
python mb.py fields --body-slide "D:\Example\CalienteTools\BodySlide" --osp HIMBO.osp --project "HIMBO Body - Vanilla High Poly Nevernude" --recipe elbow.json --title "My elbow" --package elbow.zip --json
python mb.py fields --body-slide "D:\Example\CalienteTools\BodySlide" --osp HIMBO.osp --project "HIMBO Body - Vanilla High Poly Nevernude" --recipe elbow.json --weight 100 --check-build "D:\Build\meshes\actors\character\character assets\malebody_1.nif" --json
```

To clear the XYZ offset at one index, verify the shape and index first. `patch` changes the specified rows of an existing field. A full `replace` clears every omitted row.

```powershell
python mb.py fields "D:\Example\meshes\body_1.nif" --tri "D:\Example\meshes\body.tri" --action '{"op":"patch","shape":"CBBE","morph":"ForearmSize","indices":[10711],"deltas":[0,0,0]}' --tri-out "D:\Work\test.tri" --json
```

The Python example saves the elbow recipe. Adjust its axis to your model.

For a script outside MorphBench, [set the Python import paths](install-layout.md#python-api).

```python
import json
from morphbench import MorphBench

bench = MorphBench()
project = bench.bodyslide([r"D:\Example\CalienteTools\BodySlide"], "HIMBO.osp",
                          "HIMBO Body - Vanilla High Poly Nevernude")
ed = project.editor
shape, morph = "HIMBO - Body HP", "ArmsFore"
edit = {"op": "gain", "shape": shape, "morph": morph, "amount": -0.26,
        "mask": {"mirror": True, "protect": "joins", "fade": 2,
                 "axis": {"start": [20.24, -4.77, 83.97], "end": [20.24, -4.77, 95.97],
                          "radius": 6, "feather": 0.9, "ramp": 0.45}}}
ed.apply(edit)
print(project.preview(shape, morph, amount=-0.5, weight=0)["metrics"])
ed.check_files()
with open("elbow.json", "x", encoding="utf-8") as stream:
    json.dump(ed.recipe(), stream, allow_nan=False)

variant = project.with_preset("HIMBO.xml", "HIMBO Chonky")
print(variant.preview(shape, morph, precision="trip", weight=100)["metrics"])
build = variant.build()
print(build.report["weights"], build.report["files"])
build.export("local-body.zip")
```

For built inputs use `bench.open(nif, tri=tri)` and `ed = bench.field_editor()`. Read `ed.get(shape, morph, source=True)` for the base, or omit `source` for the current field. `indices` are sorted, `deltas` are flat float32 XYZ triples, and omitted vertices have zero offsets. `ed.apply([edit1, edit2])` updates all shapes together. Use `ed.undo()`, `ed.redo()` or `ed.replay(recipe)`. CLI `--action` accepts JSON for one operation or an array, `--recipe-out` saves the result. Set `--reference` and `--combine` to compare a split against a source. For a plane use `--section` with JSON keys `origin`, `normal` and optional `radius`.

Use `ed.export_tri(path)` for a new file or `ed.tri_patch()` for the bytes and encoding report. Recipes use `morphbench.fields` version 1 and the `built` or `bodySlideSource` basis. The [plugin methods](addons.md) edit temporary fields on the plugin's own previews.

## Open older recipes

Unchanged inputs and supported operations are enough to replay an older recipe directly. Recipes with painted strokes, smoothing or mixing need a one-time conversion. Extract the [0.13.0 package](https://github.com/Vhodnoylogin/morphbench/releases/tag/v0.13.0) separately and run `development/tools/convert_013_recipe.py` from the source checkout with the old interpreter. Choose one command. Repeat `--bodyslide` for additional roots in the original priority order.

```powershell
$py = "D:\Old\Morphbench\launcher\python\python.exe"
& $py -IB development\tools\convert_013_recipe.py old.json local.json --nif "D:\Example\body_1.nif" --tri "D:\Example\body.tri"
& $py -IB development\tools\convert_013_recipe.py old-project.json local-project.json --bodyslide "D:\Example\CalienteTools\BodySlide"
```

The result contains complete offsets for each edited field. It preserves the final values and loses the old brush and undo history. Keep the original recipe and treat the converted data as private. Replay it with the same input files and topology.
