# Editing a morph field

[Русский](fields.ru.md) · [Command line](cli.md) · [Plugin SDK](addons.md)

A field is the XYZ displacement of each vertex on **one shape** at slider value +1, before skinning. A negative value reverses that same displacement. A slider can drive different fields on the body and on each garment.

## Choose the right mesh

Open **Morphs → Sliders → Open field editor** in the running application. Editing requires the local Python server. A saved static page has no editor service.

| Source | What the indices refer to | Output |
| --- | --- | --- |
| Open NIF and TRI | Vertices already built by BodySlide | A trial on a private copy and a JSON recipe |
| BodySlide project | The source NIF before Zap removes vertices | A recipe, a project ZIP and an optional verified mesh ZIP |

For a project, choose **Source**, supply a `CalienteTools/BodySlide` directory per line and use **Find projects**. The first directory containing each required relative path wins. In MO2 use the active Data tree. Select the exact project inside its OSP. Keep the original NIF and all contributing OSD files installed.

A recipe pins the input files by SHA-256, names, shape blocks, positions and indexed triangles. Use **Load recipe** after opening the same inputs. A change in model, topology or basis rejects the replay. A built TRI cannot recover vertices removed from the source. For example, our 3BA NeverNude project has 18,436 body vertices and the default build has 16,277. The editor keeps source indices through the cut. A missing matching weight in built mode leaves just one weight available.

## Reduce the effect around an elbow

1. Select **HIMBO Body - Vanilla High Poly Nevernude**, shape `HIMBO - Body HP` and slider `ArmsFore`. On CBBE or 3BA, try `ForearmSize` on the main shape. Compare +1 and −0.5 at weights 0 and 100. Orbit either view and zoom with the wheel.
2. Paint a soft mask on the elbow. Use the eraser or undo a stroke to adjust it. Mirror across X = 0 for both arms. With no strokes the mask covers all unlocked vertices. The optional limb axis limits it to a cylinder with tapered ends. Pick two distinct points on the model. Points are stored on the undeformed source even when the displayed weight changes.
3. Choose **Local gain** and set the amount to `-0.26`. Where the mask is 1, the edited displacement is 74% of the original. The rest blends towards 100%. This is a local adjustment to the field. The comparison coefficient controls how much of that field you see. Try the vector overlay and the magnitude and difference maps.
4. Check the affected parts. **Edit all shapes with this slider** applies the same spatial rule independently to each matching shape. Vertex indices are never shared across parts. Check the clothing visually for intersections. Choose **Apply edit** to commit the preview to the working copy. Undo and redo operate on complete edits. Save the recipe before switching source.
5. Check the highlighted triangles, join displacement and section lengths. The join option finds likely neck, wrist and ankle seams by position on a typical Skyrim body. For different proportions inspect all open edges or choose the mask yourself. Coincident UV splits share neighbourhoods for smoothing and boundary checks. The original indexing stays intact.

A section sums all segments inside its radius. An asterisk marks an empty or open cut. Select a small enough radius to isolate one limb and check the drawn contour before treating its length as a circumference. Triangle orientation is compared with the reference. These measurements do not simulate collisions or a character animation.

## Combine fields and make new ones

Let `M` be the final mask between 0 and 1 and `D` the effective field at this step. A new target leaves the original in place.

| Operation | Result |
| --- | --- |
| Gain | `D × (1 + M × amount)` |
| Smooth | Blend towards neighbouring vectors over 1–64 iterations, strength 0–1 |
| Mix | `D + M × amount × other` on the same shape |
| Split | Two new fields `M × D` and `D − M × D` |
| Radial | Scale the vector perpendicular to the chosen axis by `M × amount`. Negative values narrow the limb. Use a new target or add the result to D. |

After applying a split, choose a half and **Compare both halves together**. The sum should reproduce the field as it was just before the split. In the final preset use equal coefficients on the two new sliders and keep the original at zero. For independent positive and negative shapes, use separate fields and choose their coefficients in the consuming mod.

## Build and verify

**Project ZIP** saves an editable project. Give it a unique title. The ZIP contains a sibling OSP, edited OSD fields and a group XML under `CalienteTools/BodySlide`. Keep the original body and unchanged fields installed. UV, Zap and inverted sliders stay reserved.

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

Example of an operation for `--action`, using a brush centre from our HIMBO example. The Python example saves a recipe for the last two commands. Pick the point on your own mesh before using the result.

```python
import json
from morphbench import MorphBench

bench = MorphBench()
project = bench.bodyslide([r"D:\Example\CalienteTools\BodySlide"], "HIMBO.osp",
                          "HIMBO Body - Vanilla High Poly Nevernude")
ed = project.editor
shape, morph = "HIMBO - Body HP", "ArmsFore"
point = [20.24, -4.77, 89.97]
edit = {"op": "gain", "shape": shape, "morph": morph, "amount": -0.26,
        "mask": {"mirror": True, "protect": "joins", "fade": 2,
                 "strokes": [{"points": [point], "radius": 6, "feather": 0.7}]}}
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

Recipes use `morphbench.fields` version 1, basis `built` or `bodySlideSource`. A `replace` operation stores local sparse data rather than a brush history. The [plugin methods](addons.md) operate on a plugin's own previews. A preview revision is distinct from the recipe format version.
