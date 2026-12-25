# morphbench

Release packages use **Morphbench/launcher**, **Morphbench/app** and
**Morphbench/plugins**, with a `root/` archive envelope for optional MO2 Root Builder.
Existing flat installations remain supported. See [installation and migration](docs/install-layout.md).

A workbench for meshes and named morphs of Skyrim, outside the game. It opens a `.nif`, reads the
sliders from the `.tri` beside it, applies any set of values, and answers in numbers: what this
slider tears, how far the geometry now reaches, whether the collision capsules still cover the
skin. No game, no Blender, no window editor, no save
to load. Seconds, not a play session.

Русская версия этого файла — [README.ru.md](README.ru.md).

## Repository

The authoritative source is [Vhodnoylogin/morphbench](https://github.com/Vhodnoylogin/morphbench),
branch `main`, with unfinished work on `develop`. Production source and
authored resources live in `development/src/main/application/`; tests and reusable fixtures live in `development/src/test/`.
From the checkout root run `python development/src/main/application/mb.py` or `python development/tools/release-build/release.py`. This source guide links to the installed application documentation under `docs/`.
The packaged README is a separate brief installation guide.

The project was extracted from Skyrim-Mods on 2026-10-02. All 42 retained history commits,
the module contents and Git LFS were verified on 2026-10-03. The old local and remote
`Skyrim-Mods/morphbench` branches were deleted after verification; historical checkouts remain.

Version **0.10.0** adds [morph search and paging](docs/page.md), [HTTP field selection](docs/http.md)
and [SDK shortcuts](docs/addons.md). The FSMP/CBPC editor shows configured FSMP limits and
CBPC spheres and capsules on the skeleton at rest. It retains mesh search, the model sidebar, the Plugins menu,
visual capsule editing, source-preserving [PPB tuning editing](docs/ppb.md), browser API v1
and the distinction between [native file visibility](docs/visibility.md) and viewer selection.
The workspace enables **Morphs** and **Physics** (Havok, CBPC, FSMP). No provider solver runs.
Body Slots has no built-in tab and is intended for a separate plugin. Its legacy code
and scripted APIs remain available for that work.
See the [editing workspace](docs/workspace.md) and [changelog](CHANGELOG.md).

## Why this and not BodySlide

**BodySlide builds the body; morphbench checks it.** BodySlide is where sliders are authored and
meshes are generated, and it shows the result in its preview. What it does not do is tell you
whether the result holds up: a slider that stretches a seam past tearing, a bounding sphere that
was computed on the resting body and no longer contains the morphed one, a collision capsule that
leaves two thirds of the skin outside it.

These file defects can contribute to symptoms such as a part blinking out at certain angles
or a hand passing through a thigh. Those symptoms also depend on the engine and interaction mods.

morphbench measures the mesh, morph and skeleton files you select. It identifies insufficient
file bounds and gaps in capsule coverage; it does not observe runtime culling or contacts. The
point of the tool is to shorten the distance between a guess and its check: anything that can be
seen without the game should be seen without the game.

What it does **not** do: it does not author morphs, and it does not build bodies — that is
BodySlide's job and there is no reason to repeat it. It writes corrected bounding spheres,
edited or fitted collision capsules, and edited physics configurations into new files.

## What it needs

**The packages include the required runtime.** For this guide, use
**morphbench-application-0.10.0.zip**, either supplied with your local build or listed on
[GitHub Releases](https://github.com/Vhodnoylogin/morphbench/releases) after publication.
For a first installation, use **morphbench-launcher-v3-win64.zip** supplied with the build
or from [Launcher v3](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3).
If Launcher v3 is already installed, this update only needs Application.
Application contains the workbench's Python, browser assets, translations and documentation;
Launcher contains the separately versioned native Runtime (`runtime-3-win64`). Their versions are independent.
Launcher v3 only starts bundled Python; the window, options, discovery and server lifecycle
are updateable Application code. This keeps ordinary fixes out of the native package.

Both packages start at `root/Morphbench/`. Copy their `Morphbench` folders into one
writable tools folder or the game root and merge them.
Run `Morphbench/launcher/morphbench.exe`.
The result has `launcher/`, `app/` and `plugins/` under one `Morphbench` directory.
Do not copy the literal `root` folder into the game or place its contents in `Data`.

For installation through MO2, optionally use
[Kezyma's Root Builder](https://www.nexusmods.com/skyrimspecialedition/mods/31720).
Install both ZIPs as separate enabled mods, keeping `root/Morphbench` and giving
Application higher priority than Launcher.
Build the root deployment. Register the deployed
`Morphbench/launcher/morphbench.exe` in MO2. A manual external installation also works
through MO2 and does not require Root Builder. On Nexus, both downloads are Main Files,
Application Primary; Manual and Mod manager download are supported.

For the first upgrade from 0.9.0, 0.9.1 or 0.10.0 to the modular layout, use the
[updater from the new ZIP](docs/updating.md). For later updates, stop the server,
close the launcher and run these commands from `Morphbench`.

```powershell
.\launcher\python\python.exe .\app\update.py --check --package "<application.zip>" --json
.\launcher\python\python.exe .\app\update.py --package "<application.zip>" --json
```

The updater preserves native Runtime, settings and plugins. With Root Builder, sync state
back to persistent mod sources before clearing deployment and update those sources,
then rebuild. See [installation, updates and recovery](docs/updating.md) for exact steps.
Existing flat installations remain supported; cross-layout in-place updates are refused.
Migrate into a new folder and copy your settings/plugins as described there.

The split avoids reuploading unchanged native binaries and repeating their quarantine review
for each Application update. The new archive envelope changes its ZIP hash. Each upload
remains subject to Nexus security checks; the split does not guarantee antivirus approval
or a review exemption.

Blender is not bundled or needed: morphbench never touches `bpy`; it uses PyNifly's folder,
which normally happens to live among Blender's add-ons. The legacy full archive remains a
supported build format.

**From the sources**, in a working copy, you supply those yourself:

| What | Why | Without it |
|---|---|---|
| Python 3.12 | the workbench is written in it | nothing runs |
| `numpy` | all the arithmetic over vertices | nothing runs |
| `pillow` | writing frames to PNG | `render` and `sheet` stop; the browser page still works |
| **PyNifly** add-on folder | reading and writing NIF and the TRI/TRIP morph files | no file can be opened |
| .NET Framework 4 (`csc.exe`, stock on Windows) | building `morphbench.exe` | the command line still works; MO2 has no entry point |

PyNifly is found on its own in the Blender add-ons folder
(`%APPDATA%\Blender Foundation\Blender\<version>\scripts\addons\io_scene_nifly`); if it lives
elsewhere, the `pynifly` key in `morphbench.json` says where. morphbench has no NIF or TRI parser
of its own and must not have one: PyNifly's modules are the same ones that write these files, so
a second reading that could drift away from the first never appears.

Application 0.10.0 retains Launcher v1/v2 adapters and minimal host protocol 1 for v3.
Update Application first, then replace the Launcher folder with v3 while preserving its
settings. Application 0.8.6 cannot run the v3 host. From 0.8.5, use the NEW extracted
updater; see [transition steps](docs/install-layout.md). Future compatible hosts do not
require another Application build.

## Starting it

Run `python mb.py ...` from `development/src/main/application/`. In a structured release,
run `.\launcher\python\python.exe .\launcher\mb.py ...` from `Morphbench` instead.
A first look at a mesh from sources:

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

So to look at the build's meshes, morphbench has to be launched **by** MO2. That is what
`morphbench.exe` is for: it starts bundled Python with MO2 filesystem access. Application
shows the window with server state, browse root and Start/Stop/Open buttons, and owns the
server in that same Python process. The window and HTTP clients use the same workbench.
The native EXE only forwards arguments, waits and returns the exit code.

1. A release already includes the window. From sources, build it once with
   `development\tools\release-build\build.cmd` from the checkout root. Output is
   `target/launcher/morphbench.exe`.
2. In MO2, add an executable: use the release's `Morphbench/launcher/morphbench.exe`;
   `--start` raises the server and opens the page. "Start in" is not needed for a release.
   For a source build, stage the pinned Runtime's `python/` and `vendor/` plus the
   Application-owned `development/src/main/launcher/mb.py` beside `target/launcher/morphbench.exe`.
   Set `MORPHBENCH_APP` to absolute `<checkout>/development/src/main/application`; a bare v3 EXE does not
   discover system Python. See [building](docs/building.md).
3. Run that entry from MO2. The window reports whether it is under MO2, and the page will not step
   outside `Data`.

**The window is a convenience, not a condition.** MO2 launches executables rather than scripts,
which is the only reason it exists - but `python.exe` is an executable too. An entry whose
**Binary** is `<path to Morphbench>\launcher\python\python.exe` and whose **Arguments** are
`mb.py serve` does the same job: MO2 injects usvfs into it exactly the same way, and the server
sees the same merged `Data`. Set **Start in** to `Morphbench/launcher` for that variant. Anyone
who would rather not run an unsigned binary downloaded from the internet can work this way and
lose nothing but the buttons.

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

An installed structured release retains Runtime and the entry shim in `Morphbench/launcher`,
the workbench and this guide in `Morphbench/app`, and installed plugins in `Morphbench/plugins`.
Its documents remain under `app/docs/`, and browser asset routes remain `/web/*`.
`launcher/runtime-manifest.json` identifies Runtime files; `application-manifest.json`
identifies App ownership and its required Runtime. Application updates preserve settings,
launcher state, plugins and unknown user files. Old flat installations remain supported.
Source checkouts use the source layout above without requiring release manifests.

The line between the core and the presenters is hard, and there is a way to check it: if an action
cannot be performed from the command line, the line was drawn wrong. Everything the viewer can do
— turn the camera, pull a slider, colour vertices by bone, aim at a hand — is a method of the core
that the button merely calls. The side benefit is the reason for the whole arrangement: what can
be driven without a window can be driven by a script, with no person and no screen.

## Licence

morphbench is under the **GNU GPL version 3**. The full `LICENSE` file is included at the
application root and in the [source repository](https://github.com/Vhodnoylogin/morphbench/blob/main/LICENSE). The choice
was not free: morphs are read and written by PyNifly's modules, which carry a GPL-3 block, and a
program that includes them is bound by the same licence when it is handed on.

For anyone who wants to use it, the terms are the friendly ones. Use it for anything, including
your own mods. Change it, for yourself or for everyone. Hand it on — with the source, under the
same licence, with the copyright notices kept. What goes inside the release archive is decided by
licence and not by convenience: PyNifly is GPL-3 like us, `numpy` is BSD-3, `pillow` is MIT-CMU,
Python is PSF. Full archives generate `THIRD-PARTY.md` from `dependencies.json`.
The split Runtime carries these notices as `RUNTIME-THIRD-PARTY.md`, alongside the
dependency statement `runtime-dependencies.json` and the bundled licence files.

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
there is no built-in browser tab in 0.10.0. The backend supports named skeleton-node placements,
local transforms/access spheres, author defaults and temporary effective overrides, session
recipes, Body Slots schema-v1 JSON and `.bslots` exports. It does not edit game saves,
equipment or inventories. See [docs/slots.md](docs/slots.md) for the offline workflow and limits.

## Browser plugins

Application 0.10.0 includes a versioned local browser plugin host. Use API v1 to select
models, read geometry, set existing morphs, control the view and save plugin state for
the current browser tab. Installed plugins can be explicitly updated while disabled. [Contract and workflow](docs/addons.md);
[neutral source example](../../src/test/integration/fixtures/scene-inspector).

Model selection stays on the left, including during plugin previews. Search by part of
a filename or path; Enter opens the only matching mesh. Plugins have distinct coloured tabs and a separate **Plugins** menu with
folder/ZIP path loading and enable/disable controls. New compatible packages placed in
`Morphbench/plugins` are discovered and enabled automatically; a manual disable persists.
