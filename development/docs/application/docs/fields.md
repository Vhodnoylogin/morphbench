# Editing a morph field

[Русский](fields.ru.md) · [Command line](cli.md) · [Plugin SDK](addons.md)

A field is the XYZ displacement of each vertex on **one shape** at slider value +1, before skinning. A negative value reverses that same displacement. A slider can drive different fields on the body and on each garment.

## Choose the right mesh

Open **Morphs → Sliders → Open field editor** in the running application. Editing requires the local Python server. A saved static page has no editor service.

| Source | What the indices refer to | Output |
| --- | --- | --- |
| Open NIF and TRI | Vertices already built by BodySlide | A trial on a private copy and a JSON recipe |
| BodySlide project | The source NIF before Zap removes vertices | A recipe and a separate project ZIP |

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

Choose a unique title and **Download ZIP**. Install this local overlay alongside the source project. It contains a sibling OSP, an OSD for the edited data and a group XML under `CalienteTools/BodySlide`. Original shapes and unchanged fields are referenced. No body mesh is included. UV, Zap and inverted sliders remain reserved. Check permissions before sharing any derived data.

In BodySlide select the new project alone, keep the project defaults including its Zaps, enable **Build Morphs** and use a separate output directory. Project names are different but output mesh paths can be identical. Back in the editor use **Check build** for the `_0.nif` and `_1.nif` files under `meshes`. The check follows BODYTRI, tests vertex counts, indexed connectivity and the default pose, then compares the edited offsets on surviving vertices. The tolerances are 0.001 game units for default positions and 0.0002 per offset component. A different preset or Zap selection needs a separate comparison.

## Python and CLI

From the application directory with the runtime configured, or from the source application with the documented dependencies, run the following in PowerShell 7. Replace the paths with local inputs. Output files must be new.

```powershell
python mb.py fields --body-slide "D:\Example\CalienteTools\BodySlide" --json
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
```

For built inputs use `bench.open(nif, tri=tri)` and `ed = bench.field_editor()`. Read `ed.get(shape, morph, source=True)` for the base, or omit `source` for the current field. `indices` are sorted, `deltas` are flat float32 XYZ triples, and omitted vertices have zero offsets. `ed.apply([edit1, edit2])` updates all shapes together. Use `ed.undo()`, `ed.redo()` or `ed.replay(recipe)`. CLI `--action` accepts JSON for one operation or an array, `--recipe-out` saves the result. Set `--reference` and `--combine` to compare a split against a source. For a plane use `--section` with JSON keys `origin`, `normal` and optional `radius`.

Recipes use `morphbench.fields` version 1, basis `built` or `bodySlideSource`. A `replace` operation stores local sparse data rather than a brush history. The [plugin methods](addons.md) operate on a plugin's own previews. A preview revision is distinct from the recipe format version.
