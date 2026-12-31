# Native scene reader

The Windows x64 prototype links [nifly](https://github.com/ousnius/nifly)
(GPL-3.0) for NIF parsing and uses [nlohmann/json](https://github.com/nlohmann/json)
(MIT) to serialize diagnostics. [miniz 3.1.2](https://github.com/richgel999/miniz/tree/77d0dce8627735138c51770d1799a1ef48f2117d)
(MIT) reads stored and Deflate SDK v1 ZIP assets in memory. These are build inputs,
not installed Python packages. Preserve their license notices and provide
the corresponding pinned source with any binary distribution.

From the repository root, using x64 MSVC and CMake:

```powershell
git clone --branch 3.1.2 --depth 1 https://github.com/richgel999/miniz.git target/native-deps/miniz
git clone https://github.com/ousnius/nifly.git target/native-deps/nifly
git -C target/native-deps/nifly checkout --detach c90c8e9c83715c538c41822271b49f9ae5eb0702
New-Item -ItemType Directory target/native-deps/nlohmann -Force
Invoke-WebRequest https://raw.githubusercontent.com/nlohmann/json/v3.12.0/single_include/nlohmann/json.hpp -OutFile target/native-deps/nlohmann/json.hpp
cmake -S development/src/main/native -B target/native-build -A x64 "-DMB_DEPS=$((Resolve-Path target/native-deps).Path)"
cmake --build target/native-build --config Release --target Morphbench --parallel 1
target/native-build/Release/Morphbench.exe scene example.nif --weights
python -B development/src/test/native/scene_parity.py target/native-build/Release/Morphbench.exe "<MO2 parent>"
```

The comparison requires the 0.14.0 Python test environment. It reads installed
HIMBO, CBBE, 3BA and XP32 files directly. It does not establish MO2 virtual
file selection. Matrices are row-major with translation in column four,
applied to column vectors. Sparse weights are ordered by vertex index.
The hidden flag describes the file hierarchy. Unknown ancestry returns null.

## Native file commands

Run `rig skeleton.hkx` for reference matrices, parent names and ragdoll
mappings. Run `tri body.tri` for decoded XYZ rows [index, x, y, z] per
shape and morph. Both accept `--out new.json`.

Use `edit-nif source.nif request.json --out copy.nif` or
`edit-tri source.tri request.json --out copy.tri`. The destination must
be new. Supply the exact lowercase digest from scene.nifSha256 or tri.sha256
in sourceSha256. Example request bodies follow.

```json
{"sourceSha256":"<digest>","nodes":[{"block":0,"name":"skeleton.nif","translation":[3.5,null,null],"turnDegrees":[0,0,90]}]}
```

For capsules include unitsPerHavok and a capsules array. Each entry contains
body and leaf block IDs, the exact ordered children for list shapes, and any
edits to radius, material, a or b. Coordinates and radii use game units.
Null axis components retain the original bytes. A radius change sets all
three radii. Node turns postmultiply the local rotation by Rz Ry Rx.

```json
{"sourceSha256":"<digest>","edits":[{"shape":"CBBE","morph":"ForearmSize","vertices":12345,"changes":[[2759,0,0,0]]}]}
```

Replace the example vertices value with the actual vertex count from the
matching mesh. TRIP itself cannot establish this count. Changes use XYZ
displacements at weight +1. The original quantization scale is retained.
Run rig_parity.py and file_commands.py with the same two arguments as
scene_parity.py. They use the application executable directly.

## Physics frame diagnostics

Use `fsmp-frames skeleton.nif skeleton.hkx joints.json` for a list of
requests such as `[{"a":"BoneA","b":"BoneB","source":"frameInB","local":[[1,0,0,1],[0,1,0,2],[0,0,1,3],[0,0,0,1]]}]`.
The local frame is relative to the anchor named by source. Results are
node-local before center-of-mass conversion. The original NIF hierarchy
remains the display reference. HKX local poses are matched by ASCII
case-insensitive name. Ambiguous names are excluded.

Use `cbpc skeleton.nif CBPCollisionConfig.txt 33.33` to obtain nominal
endpoints for an actor weight in [0,100]. Check status before using world
coordinates. Both commands accept `--out new.json`. For differential checks
run frame_parity.py with the executable and MO2 parent directory.

## Havok

`havok skeleton.nif [--hkx skeleton.hkx]` reports direct and flat list
capsules, sphere geometry, original block IDs, all three capsule radii and
projected endpoints. Rigid frames retain root scale even under unnamed
helpers. Check the status of every body and the kind of every child.
The reported geometry is an offline NIF/HKX prediction. PPB may substitute
another rig or drive children separately at runtime.

havok_parity.py checks two XP32 skeletons with and without HKX and fourteen
PPB skeletons before and after a local edit. On the Ranaline skeletons
0.14 drops the parent edge under an unnamed helper. The test also reads
the PyNifly block graph there to recover the root for rigid scale selection.
The uncorrected 0.14 output for those feet differs from the new projection.

## Chain export

Both `export-fsmp chains.json --out system.xml` and
`export-cbpc chains.json --out files.json` take an object containing
`config` (the application settings) and `rows` (fitted chain records).
The CBPC response maps the three engine filenames to text, so the caller
can review each section before installing. The examples in export_parity.py
exercise branches, anchors, unweighted tips and escaped names.

`fsmp-frames` also accepts XML in place of the joint array. The Windows
XmlLite reader accepts explicit generic constraints directly under system,
with frameInA or frameInB. DTDs are disabled. Each projected envelope uses
the original NIF pose and Float32 limits. Angular arcs have unit radius
and 24 segments. These are authored ranges, not simulated contacts.

## Source-preserving config edits

`config-fields source.xml|source.txt` lists editable numeric tokens in source
order. The offset is a byte position. Use the array index as field in
`edit-config source.xml|source.txt changes.json --out new-file`. An example
is `{"sourceSha256":"<digest>","changes":[{"field":0,"value":1.25}]}`.
The input digest and all changes are checked before writing. The XML
source must be a UTF-8 FSMP system. Numeric weapon triangle records in
CBPC text can be edited without treating them as contact capsules.

For a mesh with an explicit HDT XML binding, add `--mesh body.nif` to
`fsmp-frames` with the corresponding XML path. The binding path must match
the selected file. A direct mesh root to shared parent to additional node
can yield a conditional attachment_setup. This prediction is isolated from
the base skeleton and does not observe a live attachment.

## Standalone viewer

Prepare the static language bundles beside the executable once at build time
with `python -B development/src/main/native/viewer_assets.py target/native-build/Release/viewer`.
This step currently reuses the Python defaults and ordered web assets.
The resulting executable reads the HTML template and defaults locally.
Run `web body.nif --tri body.tri --out viewer.html` or `payload body.nif --tri body.tri --out model.json`.
Add `--ru` for Russian. The TRI argument is optional. This path currently
uses unskinned body geometry and TRIP. Test with viewer_parity.py.

### Native PNG

`Morphbench png body.nif --tri body.tri --options view.json --out new.png`
renders an orthographic, depth-tested solid mesh with Windows Imaging Component.
The optional JSON file accepts width and height (16?4096), yaw and pitch in degrees,
and morphs keyed by TRIP name, e.g. `{"morphs":{"ArmsFore":0.5}}`.
The front view looks toward -Y. This export fits all shapes to the image.
It does not reproduce WebGL materials, overlays or a game's camera.
### Local viewer

`Morphbench serve first.nif --tri first.tri --catalog models.json --port 0`
prints a loopback URL. Open it in the browser and stop the server with Ctrl+C.
The optional UTF-8 catalog lists additional models relative to its own directory.

    [{"name":"Second/body.nif","nif":"other/body_1.nif","tri":"other/body.tri"}]

Only the command line and local manifest select paths. HTTP names select existing
entries. Preview requests leave the current model unchanged.

`web`, `payload` and `serve` accept `--skeleton skeleton.nif` and
`--slots placements.json` (the authored metadata and placements project).
Catalog entries may likewise specify skeleton and slots. Anchors use the NIF
node hierarchy. A missing anchor leaves the placement unavailable.

### Windows session

Run Morphbench.exe without arguments or use `Morphbench window`. Select a NIF,
optionally a TRI, skeleton and slots project, then start the session. Copy the
displayed loopback address into the browser. Stop releases the port. Closing
waits for the serving thread. For a hidden lifecycle check use
`Morphbench window --check model.nif` (start, stop, reuse the same port, close).

Use `--skeleton` to load the Havok view, optionally with `--hkx`. Without
an override, the viewer looks for the same filename with .hkx extension.
The ragdoll status distinguishes a mapped rig, missing data and a read error.
Capsules carry their source blocks and local endpoints. Topology is fixed.

### SDK v1

`Morphbench addon plugin.zip` validates a package without executing its contents.
Repeat `--addon plugin.zip` on `serve` to load local packages in memory for
one session. Each browser frame uses a generation-bound URL derived from
the ZIP digest. Only declared browser asset types are accepted. Files are
served from memory with a per-package sandbox policy.

The browser installs ZIPs disabled and activates them in a separate request.
Disable a plugin before updating it. Restart to reload the stored selection.
The default store is plugins next to the executable. Use --addon-store DIR
on serve for an isolated registry. native-state.json pins full ZIP hashes.
Updates retain previous packages and do not import Python registry settings.

### External script migration

Use the optional NumPy example in development/tools/morphbench_client.py
from an external script. It is separate from the runtime distribution.

```python
from morphbench_client import read_body
low, _ = read_body(exe, low_nif)
high, morphs = read_body(exe, high_nif, tri)
field = morphs.by_shape["CBBE"]["ForearmSize"]
```

The CLI writes payload JSON to stdout when --out is omitted. The example
joins the scene and payload by NIF hash and rejects unmatched TRIP shapes.
Coordinates are local XYZ before skinning. Copy arrays before editing.
It covers built body geometry, weights, bind matrices and sparse XYZ fields.
It does not emulate the Python GUI, face files or project authoring.
