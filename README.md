# MorphBench

Inspect Skyrim SE and VR meshes, apply TRI morphs and edit physics on the same model.
See where a collision capsule crosses the skin, inspect a fitted hand or
compare a joint with its animation reference pose.

[Русский](README.ru.md) · [Download for Windows x64](https://github.com/Vhodnoylogin/morphbench/releases/latest) · [Quick start](development/docs/application/docs/quickstart.md) · [Plugin SDK](development/docs/application/docs/addons.md)

## Install or update

**First installation.** Extract `root/Morphbench` from the Windows x64 `.7z` to a
writable folder outside `Data`. In `Morphbench`, use your installed 64-bit CPython
(3.12–3.15). Run `python app/mb.py` to open the viewer. If your Python needs
NumPy or Pillow, install them locally with
`python -m pip install --target packages -r requirements.txt` and try again.
[Running through MO2](development/docs/application/docs/install-layout.md) lets the
viewer see the files supplied by your mods.

**Update.** Use the Application ZIP and its updater to keep settings and plugins.
[Existing installations with Launcher v3](development/docs/application/docs/updating.md)
can keep using their launcher.

## Working with models

- **Morphs.** Open a NIF and its TRI, combine sliders and inspect how the mesh changes.
- **[Morph fields](development/docs/application/docs/fields.md).** Compare two models and correct offsets in a TRI copy.
  Use the integration with Outfit Studio and BodySlide for source projects.
- **Physics.** Switch between **Havok**, **CBPC** and **FSMP**. Show any combination
  of layers on the same skeleton. [Save the workspace as JSON](development/docs/application/docs/workspace.md)
  or export the skeleton NIF, CBPC TXT and FSMP XML separately.
- **NPC capsules.** [Edit Precision Physic Bodies capsules](development/docs/application/docs/ppb.md)
  in the Havok panel. Check which rule applies to an NPC, compare the saved NIF
  with the predicted shape and inspect motion samples from Skyrim VR.
- **FSMP reference pose.** Use a matching skeleton HKX for joint setup while the model
  stays in its NIF pose. For an HKX stored in a BSA, [select an extracted copy](development/docs/application/docs/workspace.md#fsmp-animation-reference-pose).
- **Plugins.** Read skeleton matrices and selected vertices, draw guides, link preview
  cameras and save PNGs. Check `host.info.capabilities` for optional SDK methods.

MorphBench shows the geometry and limits in your files. Motion and contact depend on
the game and its physics plugins. A spring can move beyond a configured limit during
a simulation step. [SE and VR tests](development/src/test/game/README.md) describe
the models, measurements and limits of each comparison.

[User guide](development/docs/application/README.md) · [Changelog](development/docs/application/CHANGELOG.md)

## Source and checks

| Path | Purpose |
|---|---|
| [Goals](goals.md) · [C++ migration plan](development/docs/native-application.ru.md) | `targetVersion` identifies the MorphBench milestone. `targetGameVersions` lists intended Skyrim builds. Record `createdOn` and `completedOn` as YYYY-MM-DD. Leave `completedOn` empty while open. |
| [development/src/main/application/](development/src/main/application/) | Python, web interface, translations and resources |
| [MorphBench modules](development/src/main/application/morphbench/README.md) | Shared tools, morphs, Havok, CBPC, FSMP, plugins and GUI |
| [development/src/main/launcher/](development/src/main/launcher/) | optional Launcher v3 host and compatibility shim |
| [development/src/test/](development/src/test/README.md) | automated checks, reusable fixtures and game-test instructions |
| `target/` | ignored build trees, generated icons, packages and reports |
| `development/tools/release-build/` | build and packaging scripts |
| [Architecture](architecture/), [contracts](development/docs/design.md) | graph, models and implementation constraints |
| [development/docs/](development/docs/) | manuals and [distribution rules](development/docs/application/docs/building.md) |
| [API and UI research (in Russian)](development/docs/research.ru.md) | Six areas of study, measurements and prototypes |

From the repository root with Python 3.12 and the [build dependencies](development/docs/application/docs/building.md)
installed, run

```powershell
python development/src/main/application/mb.py --help
python development/src/test/run.py
python development/tools/release-build/release.py --list
```

Game tests run separately through Skyrim Autotest. The optional native build uses
`development/tools/release-build/build.cmd` and writes to `target/launcher/`.
[Branching and release workflow](development/docs/application/docs/building.md#branches-and-releases).

[GitHub releases](https://github.com/Vhodnoylogin/morphbench/releases) · [Nexus files](https://www.nexusmods.com/skyrimspecialedition/mods/194795)

MorphBench uses [GNU GPL v3](LICENSE). Development assistance by [Codex (OpenAI)](https://github.com/codex).
