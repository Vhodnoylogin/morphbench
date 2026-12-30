# morphbench

Run `python app/mb.py` from the extracted `Morphbench` directory.
[Install or migrate](docs/install-layout.md) · [Update](docs/updating.md)

A workbench for meshes and named morphs of Skyrim, outside the game. It opens a `.nif`, reads the
sliders from the `.tri` beside it, applies any set of values, and answers in numbers: what this
slider tears, how far the geometry now reaches, whether the collision capsules still cover the
skin. No game, no Blender, no window editor, no save
to load. Seconds, not a play session.

Русская версия этого файла — [README.ru.md](README.ru.md).

## Repository

The authoritative source is [Vhodnoylogin/morphbench](https://github.com/Vhodnoylogin/morphbench),
branch `main`. See the [branching and release workflow](docs/building.md#branches-and-releases).
Production source and authored resources live in `development/src/main/application/`; tests and reusable fixtures live in `development/src/test/`.
From the checkout root run `python development/src/main/application/mb.py` or `python development/tools/release-build/release.py`. This source guide links to the installed application documentation under `docs/`.
The packaged README is a separate brief installation guide.

The project was extracted from Skyrim-Mods on 2026-10-02. All 42 retained history commits,
the module contents and Git LFS were verified on 2026-10-03. The old local and remote
`Skyrim-Mods/morphbench` branches were deleted after verification; historical checkouts remain.

**MorphBench** brings **Havok**, **CBPC** and **FSMP** together in
[Physics](docs/workspace.md). Toggle the overlays independently and save them
as a JSON workspace. The mesh keeps its NIF pose. When a matching HKX is open,
the FSMP joint setup uses its animation reference. The editor shows authored
geometry and parameters. Simulation runs in the game.

Use the [Precision Physic Bodies panel](docs/ppb.md) under Havok to check which
rule sets an NPC's capsule, preview a mirrored edit and compare saved geometry
with movement recorded in Skyrim VR.

[SDK v1](docs/addons.md) supports consistent multi-preview snapshots, indexed
geometry, guides on the model and PNG capture.
Body Slots is available through a separate plugin and the scripting API.
[Changelog](CHANGELOG.md).

## Using MorphBench with BodySlide

[Compare morphs](docs/fields.md) on two linked views at both weights. Save a new TRI with
a precise correction to a vertex or adjust a region along an axis. The input files stay intact.

Use Outfit Studio for sculpting and slider authoring. MorphBench can send its measured
changes to Outfit Studio, run BodySlide with Build Morphs and check the generated meshes
and offsets after Zap. Runtime culling and collisions still require in-game observations.

## What it needs

For a first installation, use the [Windows x64 archive](https://github.com/Vhodnoylogin/morphbench/releases/latest)
with installed CPython 3.12–3.15 x64. The [quick start](docs/quickstart.md)
covers private packages, MO2, and the optional Launcher v3 for previous installations.

| Component | Used for |
|---|---|
| NumPy | Mesh and morph computations |
| Pillow | PNG rendering and image sheets |
| PyNifly and NiflyDLL | NIF, face TRI and HKX support. Included in the Windows 7z |
| Web browser | Interactive viewer on localhost |

The Application ZIP is an update. It reuses the NIF reader in your installation.
For a source checkout set `pynifly` in `morphbench.json` to the PyNifly directory
with its matching DLL, or use the add-on discovered in Blender's add-ons folder.
The TRIP reader in MorphBench retains all nonzero offsets, including those below 0.0001 units.

## Starting it

Run the examples in `Morphbench/app` or `development/src/main/application/`.
In a Launcher v3 installation you can also run `.\launcher\python\python.exe .\launcher\mb.py`
from `Morphbench`. To inspect a mesh, run

```
python mb.py summary body.nif
```

The morph file is picked up beside the mesh by name (`--tri` names it by hand), and so is
`skeleton.nif` (`--skeleton` names it by hand), and beside the skeleton its `skeleton.hkx`,
where the game stands the bodies (`--hkx` names it by hand). Every command takes `--json` and
answers the same thing machine-readably.

The viewer as one self-contained HTML file, which opens from disk and needs no server:

```
python mb.py web body.nif --out page.html
```

The same viewer with a list of meshes to switch between, on a local port:

```
python mb.py serve
```

`serve` is idempotent on purpose: if a server is already up at that address, a second `serve` does
not start another one — it hands the running one the browse root and opens the page. Neither a
person nor a script has to remember whether it is running.

### From Mod Organizer 2, and why that matters

MO2 does not copy mods into the game folder. It shows the game a merged `Data` — every mod of the
build in one tree — and that merged view exists **only inside processes MO2 starts itself**
(usvfs, its virtual file system). A program started any other way sees the bare `Data` on disk,
where the meshes of the build simply are not.

Register your installed `python.exe` as an MO2 executable. Use the full quoted path to
`app\mb.py` followed by `serve` as arguments. Launching this entry through MO2
provides the virtual filesystem. The [installation guide](docs/install-layout.md)
includes a way to check what the process sees. The optional Launcher v3 also
provides a separate window with Start, Stop and Open controls.

Outside MO2 there is no default browse root and you name the folder yourself — on the page, with
`--root`, or in `catalogRoot`. That is deliberate: a guessed root is how you end up browsing the
`Data` of a different Skyrim install without noticing.

Step-by-step, with what the answers look like, is in [docs/quickstart.md](docs/quickstart.md).

For automation of a running server, use its [HTTP API](docs/http.md). File-based batch
calculations use `mb.py`; repeated server operations do not require clicking the viewer.

## The commands

One line each; every option and every `--json` shape is in [docs/cli.md](docs/cli.md).

| Command | What it answers |
|---|---|
| `summary`, `shapes`, `bones`, `morphs` | what mesh is open: its shapes, its bones, what each slider moves |
| `empty`, `missing` | sliders that are in the file and move nothing; sliders a recipe promised and the file does not have |
| `strain` | where a morph tears the surface — one slider, a whole set (`--slider A=1 --slider B=1`), or every pair (`--pairs`) |
| `budget` | at what value each slider crosses the tearing threshold |
| `layers` | whether cover shapes — a second skin, a seam patch — follow the skin under them, and which of them are obliged to |
| `binding` | which bones own what a morph moves, and which bones it leaves half behind |
| `bounds` | the bounding sphere in the file against the one the morphed geometry needs; `--out` puts corrected spheres in a new file |
| `colliders`, `fit` | the invisible collision capsules from the skeleton: where they sit, how much skin is left outside, and fitting them to the skin |
| `focus` | where the camera would look at a bone, a morph or a part, in numbers — and, with no key, everything it could be aimed at |
| `render`, `sheet`, `web` | a PNG frame, a set of views, the browser viewer |
| `env`, `catalog`, `serve` | whether we are under MO2, what meshes lie under a root, the page with the list |
| `workspace` | replay mode, capsule and configuration edits; export a new configuration, skeleton or session recipe |

What the bench measures and what each number means is in [docs/physics.md](docs/physics.md).
That page also explains how to verify generated files in a game test and which conclusions
require runtime evidence.

## The folder

The source checkout has this layout. Paths in the layer documentation are relative to
`development/src/main/application/` unless a repository-relative path is given.

| Source path | What is there |
|---|---|
| `development/tools/release-build/` | build and packaging scripts |
| `development/src/main/application/mb.py` | command-line client of the facade |
| `development/src/main/application/mb_distribution.py`, `mb_paths.py`, `update.py` | release verification, path discovery and the local Application updater |
| `development/src/main/application/morphbench/` | API and domain modules for common operations, morphs, physics, plugins, GUI and slots |
| `development/src/main/application/presenters/` | compatibility imports for earlier Python clients |
| `development/src/main/application/web/` | page markup, CSS and the public plugin SDK |
| `development/src/main/application/locale/` | language folders of JSON text sections |
| `development/docs/application/docs/` | the documentation linked below |
| `development/src/main/launcher/` | C# source, build manifest, entry shim |
| `development/src/test/` | checks; run `python development/src/test/run.py` from the checkout root |
| `development/src/test/game/fixtures/` | reusable test fixtures, generators and game-test instructions |
| `development/tools/release-build/dependencies.json` | dependency roles, provenance and licences |
| `target/` | ignored builds, generated EXE/icon files, staging trees, ZIPs and reports |
| `LICENSE` at the checkout root | GNU GPL version 3 |

The module, browser, launcher and test directories each carry a short README
in both languages explaining their layer boundary. Generated output is not committed;
authoritative binary source resources require their origin, licence and role.

The application and its guides live in `app`, browser plugins in `plugins`.
The Windows distribution also supplies `vendor/io_scene_nifly` and `requirements.txt`.
`application-manifest.json` tracks owned files, including the shim for older installations.
A separately installed Launcher v3 retains its own `launcher/runtime-manifest.json`.
Updates preserve settings, plugins and other user files.
Source checkouts use the source layout above without requiring release manifests.

The line between the core and the presenters is hard, and there is a way to check it: if an action
cannot be performed from the command line, the line was drawn wrong. Everything the viewer can do
— turn the camera, pull a slider, colour vertices by bone, aim at a hand — is a method of the core
that the button merely calls. The side benefit is the reason for the whole arrangement: what can
be driven without a window can be driven by a script, with no person and no screen.

## Licence

See [GNU GPL version 3](https://github.com/Vhodnoylogin/morphbench/blob/main/LICENSE)
and the copy in `app/LICENSE`. The packaged `app/dependencies.json` records third-party
origins. The Windows archive includes `vendor/io_scene_nifly/NATIVE-LICENSES.txt`.
The [build guide](docs/building.md) identifies the corresponding source archives.

## Documents

| Document | What is in it |
|---|---|
| [docs/quickstart.md](docs/quickstart.md) | the first hour: install, open a mesh, read the answer, launch from MO2 |
| [docs/cli.md](docs/cli.md) | every command of `mb.py`, every option, and what `--json` returns |
| [docs/page.md](docs/page.md) | the viewer in the browser: what each panel does and what the picture means |
| [docs/physics.md](docs/physics.md) | what the bench measures — reach spheres and collision capsules |
| [docs/workspace.md](docs/workspace.md) | the four modes, capsule/configuration editing, session replay and limits |
| [docs/localisation.md](docs/localisation.md) | how the texts are laid out and how to add a language |
| [docs/building.md](docs/building.md) | building `morphbench.exe` and the release archive: what is bundled and under what licence |
| [docs/updating.md](docs/updating.md) | install Runtime and Application, update locally, recover an interruption and migrate an older release |

Each of these exists twice, in English and in Russian: `NAME.md` and `NAME.ru.md`.

## Development assistance

Developed with assistance from [Codex (OpenAI)](https://github.com/codex).

[Implementation contracts](https://github.com/Vhodnoylogin/morphbench/blob/main/development/docs/design.md)
stays in the source repository and is not included in the end-user archive.

## Editing workspace

The development viewer enables **Morphs** and **Physics** (Havok, CBPC, FSMP), with mode tabs above the view, models
on the left and an inspector on the right. Edit supported collision capsules, save a
replayable workspace and export new files. The Physics editor preserves source text;
**Body Slots** is intended for a separate plugin. FSMP XML/CBPC TXT editing is also available through `mb.py workspace`
and the local HTTP API. Physics shows nominal FSMP limits. CBPC source fields remain editable;
its spheres and capsules can be previewed at a selected actor weight on the loaded rest skeleton.
See [the workspace workflow](docs/workspace.md) for controls, automation and offline limits.

## Offline Slots mode

Local preview variants add independent author → definition → variant inheritance. Session recipes preserve variants and edit targets; `mb.py slots --editor` recovers unfinished projects and exports unbound placement presets. Authored JSON and `.bslots` remain authored-only. See [the Slots workflow](docs/slots.md).

Experimental Slots authoring remains available through `mb.py slots` and the local HTTP API;
it has no built-in browser tab. The backend supports named skeleton-node placements,
local transforms/access spheres, author defaults and temporary effective overrides, session
recipes, Body Slots schema-v1 JSON and `.bslots` exports. It does not edit game saves,
equipment or inventories. See [docs/slots.md](docs/slots.md) for the offline workflow and limits.

## Browser plugins

Application includes a versioned local browser plugin host. Use API v1 to select
models, read geometry, set existing morphs, control the view and save plugin state for
the current browser tab. Installed plugins can be explicitly updated while disabled. [Contract and workflow](docs/addons.md);
[neutral source example](../../src/test/integration/fixtures/scene-inspector).

Model selection stays on the left, including during plugin previews. Search by part of
a filename or path; Enter opens the only matching mesh. Plugins have distinct coloured tabs and a separate **Plugins** menu with
folder/ZIP path loading and enable/disable controls. New compatible packages placed in
`Morphbench/plugins` are discovered and enabled automatically; a manual disable persists.
