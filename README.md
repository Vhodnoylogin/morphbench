# MorphBench 0.11.0

Inspect Skyrim meshes, apply TRI morphs and edit physics on the same skeleton.
Compare a fitted hand with its collision capsule, check a joint against an animation
reference pose, or save a workspace for a plugin author.

[Русский](README.ru.md) · [Download for Windows x64](https://github.com/Vhodnoylogin/morphbench/releases/download/v0.11.0/morphbench-0.11.0-win64.7z) · [Quick start](development/docs/application/docs/quickstart.md) · [Plugin SDK](development/docs/application/docs/addons.md)

## Install or update

**First installation.** Extract the 7z and copy `root/Morphbench` to a writable location.
Start `Morphbench/launcher/morphbench.exe`. The archive includes Launcher v3, Python
and the required libraries. Launch through MO2 for access to its virtual Data folder.
[MO2 and Root Builder setup](development/docs/application/docs/install-layout.md)

**Existing installation.** Use the [Application ZIP](https://github.com/Vhodnoylogin/morphbench/releases/download/v0.11.0/morphbench-application-0.11.0.zip).
For the transition from 0.9.x, 0.10.0, RC1 or RC2, run the updater from the
**newly extracted ZIP** against the installed directory. The older path checks
reject new subdirectories. [Upgrade with settings and plugins intact](development/docs/application/docs/updating.md)

## What changed

- **Physics** contains **Havok**, **CBPC** and **FSMP**. Select a tool and independently
  toggle any combination of the three overlays. [Save and reopen a workspace](development/docs/application/docs/workspace.md)
  or export a NIF, TXT or XML for the corresponding system.
- **FSMP** can use a matching skeleton HKX for joint setup while the displayed body stays
  in its NIF pose. In our VR finger test the maximum frame error fell from 0.523 to 0.0017 game units.
  The editor shows authored geometry and limits. Springs can move past those limits in the game.
  If the game reads the HKX from a BSA, [select an extracted copy](development/docs/application/docs/workspace.md#fsmp-animation-reference-pose).
- **SDK v1** adds revision checks, full skeleton matrices, sphere guides and paired previews.
  Read selected vertices from several shapes in one request, link cameras and capture PNGs.
  Discover optional methods through `host.info.capabilities`. Existing single-preview calls still work.
- Morph lookup avoids building a new list on every query. Shape visibility reuses a name index.

[SE and VR measurements](development/src/test/game/fixtures/hand-physics/qualification-0.11.0.md) · [User guide](development/docs/application/README.md) · [Changelog](development/docs/application/CHANGELOG.md)

## Source and checks

| Path | Purpose |
|---|---|
| [development/src/main/application/](development/src/main/application/) | Python, web interface, translations and resources |
| [MorphBench modules](development/src/main/application/morphbench/README.md) | Shared tools, morphs, Havok, CBPC, FSMP, plugins and GUI |
| [development/src/main/launcher/](development/src/main/launcher/) | native host and Python bootstrap |
| [development/src/test/](development/src/test/README.md) | automated checks, reusable fixtures and game-test instructions |
| `target/` | ignored build trees, generated icons, packages and reports |
| `development/tools/release-build/` | build and packaging scripts |
| [Architecture](architecture/), [contracts](development/docs/design.md) | graph, models and implementation constraints |
| [development/docs/](development/docs/) | manuals and [distribution rules](development/docs/application/docs/building.md) |

From the repository root with Python 3.12 and the [build dependencies](development/docs/application/docs/building.md)
installed, run

```powershell
python development/src/main/application/mb.py --help
python development/src/test/run.py
python development/tools/release-build/release.py --list
```

Game tests run separately through Skyrim Autotest. The optional native build uses
`development/tools/release-build/build.cmd` and writes to `target/launcher/`.
Branch features from `develop` as `dev/<feature>`. Merge finished features into
`release_<version>`, merge the verified release into `main`, then synchronize `develop`.

[GitHub releases](https://github.com/Vhodnoylogin/morphbench/releases) · [Launcher v3 and matching Nifly sources](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3) · [Nexus files](https://www.nexusmods.com/skyrimspecialedition/mods/194795)

MorphBench uses [GNU GPL v3](LICENSE). Development assistance by [Codex (OpenAI)](https://github.com/codex).
