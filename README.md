# Morphbench

A Windows workbench for Skyrim NIF/TRI meshes, morphs, bounds and skeleton collision
capsules. Version 0.10.0 adds multi-term search and paging to the morph sliders.
On develop, **Physics** groups **Havok**, **CBPC** and **FSMP**. Compare all three layers
on one rest skeleton and [save the setup](development/docs/application/docs/workspace.md)
as a single JSON workspace. Body Slots has no built-in tab.

[Русская версия](README.ru.md) · [User guide](development/docs/application/README.md) ·
[Installation](development/docs/application/docs/install-layout.md) · [Quick start](development/docs/application/docs/quickstart.md)

This is the canonical source repository, [Vhodnoylogin/morphbench](https://github.com/Vhodnoylogin/morphbench).
Released source belongs on `main`; the active development branch is `develop`.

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

From the checkout root, with Python 3.12 and the documented dependencies:

```text
python development/src/main/application/mb.py --help
python development/src/test/run.py
python development/tools/release-build/release.py --list
```

Build the optional Windows launcher with `development\tools\release-build\build.cmd`; output stays in
`target/launcher/`. See [building and release rules](development/docs/application/docs/building.md).
The source layout does not change installed packages: they retain
`root/Morphbench/{launcher,app,plugins}` and their documented entry points.

Released downloads are [GitHub release assets](https://github.com/Vhodnoylogin/morphbench/releases)
and [Nexus files](https://www.nexusmods.com/skyrimspecialedition/mods/194795).
GitHub lists [published Application builds](https://github.com/Vhodnoylogin/morphbench/releases)
and the separate [Launcher v3 release](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3).
For a local development build, use the Application ZIP provided with that build.
Download both packages for a first installation. Existing Launcher v3 users only need the Application
update. Nexus also keeps the two components as separate downloads.
The optional `morphbench-nifly-corresponding-source.zip` is the matching C/C++ source
of the bundled Nifly/PyNifly dependency, not an installation package. Those third-party
sources are not vendored in this repository; its pins and build recipe refer to them.
The native host starts bundled Python; Application owns the launcher window and server.
Existing Launcher v1/v2 adapters remain supported. Update Application before installing v3.
Morphbench is licensed under [GNU GPL v3](LICENSE) and developed with assistance from
[Codex (OpenAI)](https://github.com/codex).
