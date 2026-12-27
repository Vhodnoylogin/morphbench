# Morphbench implementation contracts

Paths for the core, presenters, web and locale are relative to
`development/src/main/application/`. The host lives in `development/src/main/launcher/`.
See [distribution](application/docs/building.md) for versioning, source and compatibility rules.
For a running instance use the documented [HTTP routes](application/docs/http.md)
and launch through the MO2 bridge when the virtual filesystem is needed.
File-based calculations use the Application CLI.

## What the workbench does

MorphBench opens a Skyrim NIF, reads TRI morphs and inspects the deformed
geometry. The **Physics** tab places Havok, CBPC and FSMP layers in the same
scene. Users can save a combined workspace and reopen it, or export edited
assets separately as NIF, TXT and XML. BodySlide remains responsible for
building bodies and creating morphs.

The NIF pose supplies the displayed mesh. An explicitly selected or adjacent
animation skeleton HKX can supply the FSMP reference pose. The
[game checks](../src/test/game/README.md) distinguish the reference pose,
the physical body after a solver step and the skinning palette sampled in the
lighting pass. These measurements have different coordinate systems and times.

## Application boundary

The public Python API stays in `morphbench/api.py`. Each domain provides its
own session operations to `MorphBench`. CLI and UI actions delegate to the facade.
Computations and file validation can run headlessly. Display code consumes the
result. `morphbench/gui/bench.js` mirrors facade calls in the browser. The command
entry is `App.invoke(method, ...args)` in `morphbench/gui/app.js`.

Host-only session staging is owned by `MorphBench.edit_session`, not by a presenter.
`SessionEdit` isolates view/placements/sliders/navigation and optionally geometry/source
documents while retaining the authoritative Config and read-only loaded model. A successful
commit transfers state and invalidates the candidate; callers must not retain its mutable
owner references. HTTP callers hold their existing session lock. Registry/filesystem writes
are outside this in-memory transaction. This host infrastructure object is not an add-on or
workspace-dispatch command. Pure `recipe_actions` validation and facade `workspace_source`
keep recipe/loaded-byte identity policy out of CLI/HTML/HTTP adapters.
Keep Config defaults isolated per instance. Supply recipe identity and plugin state limits
explicitly to validators. Preserve CLI, HTTP (including /web/*), SDK and plugin interfaces.
See [preset restoration](../../architecture/graph/functional/morphbench-preset-w4.md).

Keep source meshes and skeletons intact. `bounds_write` and `collider_save`
require a new path. The new files can be installed in a separate mod.

## Source layout

See the [module map](../src/main/application/morphbench/README.md).
Shared geometry and file readers in `common` are independent of the GUI.
`physics/workspace.py` prepares a detached preview. CBPC owns its contact
interpolation, FSMP its joint frames, and Havok the distinction between bone and
body coordinates. The chain exporters share `physics/common/chains.py`.
`physics/common/geometry.js` contains their shared projection primitives.
Cross-domain data helpers belong in `common`. The module map covers the
Python imports preserved for existing tools.
`plugins` owns SDK sessions and package storage. The runtime plugin directory is
separate from this source package. Legacy `presenters` paths alias the canonical
module objects. The page, PNG renderer and host window live under `gui`.
`mb.py` is the Application entry point. The native host and Python shim in
`development/src/main/launcher` forward arguments to the updatable Application.

Two cross-cutting rules that hold in every layer:

- **No adjustable number lives in the code.** It goes into `morphbench/config.py` defaults, which
  write `morphbench.json` on first run. Paths, sizes, angles, thresholds — settings, not constants.
- **No text lives in the code.** Every string a person reads is a key into `locale\<lang>\*.json`,
  reached through `t("some.key", name=value)`. Keys are short latin labels, never English
  sentences. Substitution is **by name** (`%(name)s`), never by position. Details in
  [docs/localisation.md](application/docs/localisation.md).

## The places that look like a mistake and are not

Read this section before you simplify anything. Each of these was paid for by a real breakage.

**`environment.dir_exists()` does not use `Path.is_dir()`, and `file_exists()` does not use
`Path.is_file()`.** Under MO2 the file system is swapped out by usvfs, and a *virtual* folder —
`Data\meshes`, assembled out of mods — answers `is_dir()` with "no": the attribute check goes past
the substitution. `os.listdir()` on it works, and `open()` on a virtual file works. So the folder
exists if it can be listed and the file exists if it can be opened. Swap these helpers for the
obvious `pathlib` calls and the tool loses every folder it was started to browse. Same reason
`same_file()` and `Environment.allows()` compare `normcase(normpath(abspath(...)))` and **never**
`resolve()`: resolving a virtual path leads away into the folder of one mod, and `Data` stops
being its parent.

**`Environment.inside_mo2()` declares `restype`/`argtypes` on `GetModuleHandleW`.** Without them
ctypes cuts the 64-bit HMODULE down to 32 bits, and a DLL base whose low bits happen to be zero
gives a false "not under MO2".

**The journal has sinks that drop out one at a time instead of raising.** `Journal.log` never
raises — not when a sink fails, not when there are no sinks. This is not defensive habit: the
server once wrote a log line into the pipe held by the launcher window, the window was killed, the
write failed *inside sending a response, before the headers*, and the client got a dropped
connection without a word. A failing journal was taking every served request down with it. So: a
sink that fails is marked dead and is not called again, the surviving sinks get one line saying
which sink died, and nothing propagates outward. Keeping quiet about a lost sink would be the same
loss of information all over again, which is why that note exists.

**`WebServer.watch_parent()` calls both `httpd.shutdown()` and `self.close()`.** They do different
jobs. `shutdown()` stops the serving loop; `close()` (`server_close()`) releases the listening
socket. Stop the loop alone and the server becomes a black hole: the connection is accepted, no
answer ever comes, and the client waits out its own timeout. The watch itself exists because a
launcher window killed *hard* (crash, End task, log-off) never gets to stop its child, and the
orphan holds the port, goes on reading through a usvfs view that is already stale, and — since the
entry point is idempotent — the next launch quietly attaches to exactly that dead process.

**A wildcard bind address is not dialled on Windows.** `_WILDCARD = ("0.0.0.0", "", "::", "*")`
and `dial_host()` turns any of them into `127.0.0.1`. "Listen on everything" is not an address you
can connect to — Windows answers `WSAEADDRNOTAVAIL`. Both `WebServer.url` and `ServerLink` go
through `dial_host`; remove it and a server bound to `0.0.0.0` becomes unreachable from its own
launcher.

**The page's `rnd()` in `morphbench/common/core.js` reproduces Python's half-to-even rounding.** It is not
`toFixed` with extra steps. On an exact binary half (0.125, 22.25) it rounds to the even side the
way Python's `round()` does, and only otherwise falls back to `toFixed`, which gets the last digit
right where the product `x * k` would already have lied. The reason: the page's `view_state()` and
the core's must print the same numbers, because the panel shows an `mb.py render` command line
that has to yield the same frame. The same applies to `Palette.hsvToRgb` and `vertexNormals` in
that file — they are deliberate one-for-one mirrors of `colorsys.hsv_to_rgb` and
`model.vertex_normals`, so the PNG and the page agree to the bit. Change one side, change both.

**The page scripts are classic scripts, not ES modules.** The load order is declared once, in
`PageAssets.SCRIPTS` (`morphbench/gui/assets.py`), and nowhere else. Top-level declarations of one
script are visible to the next, which is what makes the same list work both **linked** (the server
hands the files out one by one, so a reload shows an edit) and **inlined** (everything folded into
one file that opens over `file://`). A module would buy nothing and would break the inlined shape
outright: a browser refuses to `import` over `file://`. Related: when inlined, the `"use strict"`
of every file but the first becomes a harmless string statement — that is known and cheaper than
teaching the files about the two cases.

**A local variable must never be called `t`.** `from .i18n import t` sits at module scope in
eighteen files; `t` is the translation function. A local named `t` shadows it silently, and every
message in that scope turns into a `TypeError` or the wrong text at the worst possible moment —
inside error handling. Use `tri`, `tick`, `text`, anything. (On the page it is the other way round:
the texts object is capital `T`, and a JS local `t` is fine.) Two neighbours of the same rule:
`t()` keys are always spelled out literally in the call, never held in a variable — a key reached
through a variable is invisible to `grep` and to the catalogue check; and a translated string is
never a default argument value, because defaults are evaluated at import, before the language of
the run is known (see the `empty` parameter of `morphbench.common.text.table`).

**Config selects the CLI language before argparse builds its help.** `main()` constructs
`Config`, which calls `i18n.use`. `COMMANDS` stores the help keys at import time and
`Command.add_to` translates them when building the parser. Command names supply
`cli.cmd.*` keys. For ordinary string options `_options` removes hyphens from the flag
to form the last part of its key. `mb.catalogue_keys()` exposes both generated and
explicit keys to the translation tests. `i18n.CATALOGUE` also reads `MORPHBENCH_LANG`
at first import so messages emitted before settings load respect that override.

`mb.WITHHELD` excludes the legacy chain generators `chains` and `physics`
from the CLI. `offered()` drives the argument parser, while `catalogue_keys()`
reads all of `COMMANDS`, including those generators. The supported
`workspace` command and the three physics editors have their own entry points.
See `development/src/test/integration/test_physics.py::TestWithheld`.

**`ColliderSet` keeps two frames per bone, and `fit` takes a `matrix`.** `matrix(bone)` is the
node; `body_matrix(bone)` is where the game stands the bone's body - the node times the ragdoll
offset read from skeleton.hkx (`ragdoll.py`). The capsules of the file are numbers in the
second, and everything about the bodies goes through it: fitting, clearance, the capsule table,
every picture. It looks like one frame too many only until a werewolf's head capsule comes out
of the game turned by 90 degrees - which is what happened while there was one. The bumper is no
ragdoll body and stays on its node. `chain_capsules` hands `matrix(link)` to `fit` on purpose:
SMP and CBPC hang their capsules on the bone itself, and without the argument they would be
seated on a ragdoll that has nothing to do with them.
`development/src/test/integration/test_physics.py::TestFacade::test_chain_capsules_stay_on_the_node_whatever_the_ragdoll_says`
is the check.

**Other deliberate oddities, shorter:**

| Looks wrong | Why it is right |
|---|---|
| `Config` rewrites `morphbench.json` on start-up | it only fills in keys a newer version added; values the user set are untouched. Without it, new adjustable numbers hide in the code |
| `morphs/__init__.py` keeps a morph that moves no vertex | it is in the file, takes a value and reads back — only a tool that shows it can tell its owner the slider does nothing. That is one of the four things this bench exists to find |
| `morphs/__init__.py` clips a vertex index past the end of the shape instead of raising | it means the `.tri` was built against a different mesh; falling over in the middle of a report is worse than a short answer |
| `api_environment()` runs **without** the lock | it reads the registry, not the facade, and `ServerLink.probe()` telling our server from another program must not wait behind a walk of a large folder |
| `api_shutdown()` starts a thread to call `shutdown()` | the answer must leave before the serving loop stops, and `shutdown()` waits for that loop — it cannot be called from the request's own thread |
| `nifpatch.py` edits raw NIF bytes | PyNifly's bounding-sphere setter raises no error and quietly changes nothing. The module is tiny on purpose and parses only block lengths. When PyNifly learns to write the sphere, delete it |
| `release.py` imports nothing from the workbench and re-reads `locale\` itself | a release must be buildable on a machine where numpy and PyNifly are absent and the workbench would not start |
| `dependencies.json` lists what goes **in**, never what stays out | an explicit dependency/content list prevents unrelated products or local output from entering a release |
| `*.cmd` is forced to CRLF in `.gitattributes` | `cmd.exe` loses its place in a batch file with LF endings and non-ASCII bytes and starts running lines in fragments |

## How to check the work

Run these commands from the source checkout root:

```
python development/src/test/run.py                 every suite, one summary line at the end
python development/src/test/run.py test_tri.py     one suite, by file-name pattern
python development/src/test/run.py unit            unit tests only
python development/src/test/run.py integration     offline integration only
```

`unittest` from the standard library only; no outside framework, and the checks live **outside**
the `morphbench\` package. The language is pinned to `en` by `run.py` and `common.py`, because
several checks compare message text word for word.

**No suite reads a file of the mod build.** Bodies are built in memory from `Shape`, `Bone`,
`BodyModel`, `Morph`, `MorphSet` (builders including the outward-wound cube in `development/src/test/common.py`) and attached with `MorphBench.attach`. Settings go to a temporary folder, so the
real `morphbench.json` is never touched. Running under MO2 is imitated by replacing
`Environment.inside_mo2`, installed games by replacing `Environment.game_roots`.

The suites that need PyNifly to write a real file (`test_tri`, `test_nif`, `test_serve`, parts of
`test_bounds`, `test_focus`, `test_colliders`, `test_catalog`, `test_cli`) **skip themselves** with
a plain reason when the add-on is absent. A skip is not a failure — it is an honest "there was
nothing to check with". What each suite covers is tabulated in [development/src/test/README.md](../src/test/README.md).

Two checks guard the rules of this file directly: `test_layers.py` guards the layer boundary, and
`test_i18n.py` guards the catalogue — a missing key, substitution by position instead of by name,
a malformed locale file, a key left as an English sentence.

## What not to touch

- **`morphbench/common/nifpatch.py`** beyond what it already does. It is the only place that touches raw
  NIF bytes, deliberately tiny. Parsing the format is PyNifly's job; do not grow a second reader.
- **A second NIF or TRI parser anywhere.** PyNifly's modules are the same ones that write these
  files. A reading of our own would drift away from the writing without saying so.
- **A second Havok reader.** `ragdoll.py` takes the packfile container of skeleton.hkx -
  sections, fixups, which object is of which class - from PyNifly's `pyn.havok_packfile` and
  decodes on top only the three classes PyNifly does not: the skeleton, the mapper and the
  ragdoll instance. It reads the size of an `hkArray` itself because PyNifly's helper knows only
  the place a 64-bit file keeps it in; the rest of the container stays PyNifly's.
- **`vendor\` in a release build.** Third-party sources travel as they were taken; edits belong
  upstream. The bundle list and the licences are stated in `dependencies.json` and produce
  `THIRD-PARTY.md`, which the GPL-3 obliges us to ship.
- **Somebody else's mod files.** The bench reads meshes and skeletons and writes only to new
  paths. Nothing here edits a file it did not create.
- **Machine settings and generated output.** `morphbench.json` and `morphbench.log` are local
  state. `target/launcher/morphbench.exe`, `target/launcher/morphbench.ico`, icon previews,
  staging trees and release archives are ignored build products. Maintain
  `development/tools/release-build/make-icon.py` as the icon source; do not commit generated binaries through LFS.
- **The `_TRUE` list in `morphbench/gui/serve.py`.** It is URL protocol, not text — it stays latin
  whatever language the run speaks, and its last entry (the Russian "yes", written as an escape)
  is kept so links already typed by hand go on working.

## Where the rest is

| Document | What it answers |
|---|---|
| [README.md](application/README.md) | what the tool is, what it needs, how to start, the folder tour |
| [docs/quickstart.md](application/docs/quickstart.md) | the first hour: install, open a mesh, read the answer, launch from MO2 |
| [docs/cli.md](application/docs/cli.md) | every `mb.py` command, every option, what `--json` returns |
| [docs/page.md](application/docs/page.md) | the viewer in the browser: each panel and what the picture means |
| [docs/physics.md](application/docs/physics.md) | reach spheres and collision capsules: what is measured and why |
| [docs/localisation.md](application/docs/localisation.md) | how texts are laid out and how to add a language |
| [docs/building.md](application/docs/building.md) | building `morphbench.exe` and the release archive; what is bundled and under what licence |
| [development/src/test/README.md](../src/test/README.md) | what each suite covers and what it needs |

Keep English and Russian user documentation aligned.

See the module docstrings for local design constraints and the HTTP [route reference](application/docs/http.md) for request and response formats.
