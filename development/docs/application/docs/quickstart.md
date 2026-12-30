# morphbench: the first hour

BodySlide builds the body; morphbench checks it. It opens what was built — the `.nif`, the `.tri`
of morphs beside it, the skeleton — and answers whether the sliders, the bounding spheres, the
collision capsules and the swinging-physics settings hold up. Outside the game, in seconds,
with no save to load and no Blender to start.

This page covers the first hour: unpacking, opening a mesh, reading the answer, and the two ways
to run the tool — plain command line, and launched from Mod Organizer 2 so that the meshes of the
whole build are visible. Every command and every option is in [cli.md](cli.md); what the numbers
mean physically is in [physics.md](physics.md); the whole tool at a glance is in
[../README.md](../README.md).

## What you need

Download the Windows x64 `.7z` from [Releases](https://github.com/Vhodnoylogin/morphbench/releases/latest).
Copy `Morphbench` from inside `root` to a writable folder outside the game's `Data`.
The archive includes the NIF library. Use a 64-bit installation of CPython 3.12–3.15 on Windows.
In the extracted `Morphbench` directory, run

```powershell
python app/mb.py
```

The browser opens at a local address. Keep the terminal running. Use Ctrl+C in that
terminal or `python app/mb.py serve --stop` from a second terminal to stop the server.

If NumPy or Pillow is missing, install the pinned wheels into a private directory with the same Python.

```powershell
python -m pip install --target packages -r requirements.txt
python app/mb.py
```

This command leaves other Python projects alone. Use a fresh `packages` folder when
switching Python minor versions. MorphBench performs no automatic downloads.
The [installation guide](install-layout.md) covers MO2 and the optional Launcher v3.
For application-only updates, use the [update guide](updating.md).

## Opening a mesh

Run commands that use `mb.py` from `development/src/main/application/`.

```
python mb.py summary "meshes\actors\character\character assets\femalebody_1.nif"
```

From `Morphbench` replace `python mb.py` with `python app/mb.py`.
On Launcher v3, the alternate command is `.\launcher\python\python.exe .\launcher\mb.py`.

Four lines come back, and they are worth reading slowly the first time:

| line | what it tells you |
|---|---|
| `mesh:` | the file that was opened |
| `morphs:` | the morph file found beside it, and its format — `TRIP` or `FRTRI` |
| `shapes / vertices / bones / sliders` | how big this thing is and how many sliders it carries |
| `extent:` | the box the geometry occupies at rest, in model units |

A `morphs:` line reading `none` is already an answer: the body was built without morphs, and
every slider-related check below has nothing to work on.

Two files are picked up without being named. The morph file is the one beside the mesh with the
same name minus the weight suffix (`femalebody_1.nif` → `femalebody.tri`); `--tri` names another
one. A `skeleton.nif` in the same folder is opened together with the mesh; `--skeleton` names
another one. Both matter, because the capsules live in the skeleton and not in the body.

`--json` works on every command and returns the same answer machine-readably. It is the same data
the page and the window use — there is no second implementation behind them — so anything you see
by eye can be put in a script without re-deriving it.

Messages come out in the language of the machine. `MORPHBENCH_LANG=en` (or `ru`) overrides that for
one run, and the `language` setting for good. A language here is a folder of small JSON files, not
a single file, which is why adding one touches no existing text — see
[localisation.md](localisation.md).

## The questions of the first hour

| what you want to know | command |
|---|---|
| what is in this file at all | `summary`, `shapes`, `bones`, `morphs` |
| is a slider dead, or missing entirely | `empty`, `missing` |
| does a morph stretch or tear the surface | `strain` |
| do the outer layers follow the skin under a morph | `layers` |
| does a part blink out of existence at some angles | `bounds` |
| where the collision capsules sit and how badly they miss | `colliders --clearance` |
| what can swing, on which engine, and is the settings file sane | `chains`, `physics` |
| what does it actually look like | `render`, `web`, `serve` |

Full options, defaults and the shape of every `--json` answer: [cli.md](cli.md).

## A frame and a page

```
python mb.py render body_1.nif --view side --colour strain --morph CLAWBelly --out frame.png
```

```
python mb.py web body_1.nif --out page.html
```

`render` writes one PNG. `web` writes **one** HTML file with nothing fetched from outside: it opens
from disk, the body turns with the left mouse button, the wheel zooms to the point under the
cursor, the right button pans, a double click resets. Every slider of the mesh gets its own control
and the body changes live. At the bottom of the panel the page shows its own view state as the same
JSON `--json` gives, and the equivalent `mb.py render` command — so anything found by hand with the
mouse can be repeated in a script without guessing at numbers.

The local server sends the combined viewer script and stylesheet on each reload.
`save()` embeds both in standalone HTML.
See the [page guide](page.md).

## Running it from Mod Organizer 2

Add a [Python entry in MO2](install-layout.md#mod-organizer-2) to see the merged `Data`.
Stop an earlier session started outside MO2 before using this entry. Choose the
intended profile, run the entry, then check for a mesh unique to that profile.
You can use the `env` command with the same executable to inspect the detected environment.

The examples below use the extracted `Morphbench` directory.

```powershell
python app/mb.py env
python app/mb.py serve --status
python app/mb.py serve --stop
```

With Launcher v3, `.\launcher\morphbench.exe --diag` also runs launch diagnostics.

## Outside MO2: name the browse root yourself

There is no default browse root outside MO2, and that is deliberate — guessing at one folder of a
disk full of meshes helps nobody. Name it with `--root`, in the field on the page, or once and for
all with `catalogRoot` in the settings. Then the catalogue lists what is under it:

```
python mb.py catalog "D:\meshes"
```

The listing is numbered, and that number (or a piece of the path) can be used instead of a path:
`render --entry 3`, `web --entry femalebody`. `--all` adds the meshes that have no morph file.

## Settings you may touch in the first hour

`morphbench.json` is created beside `mb.py` on the first run, from the built-in defaults, and keys
that a newer version adds are written into an older file by themselves — so what is adjustable can
always be seen.

| key | what it is for | default |
|---|---|---|
| `language` | `auto` for the machine's language, or a folder of `locale\` | `auto` |
| `pynifly` | the PyNifly add-on folder, when it is not where it usually is | empty |
| `catalogRoot`, `catalogSubdirs` | the browse root outside MO2, and which subfolders to search | empty, `["meshes"]` |
| `serveHost`, `servePort` | where the page is served | `127.0.0.1`, `8767` |
| `baseShape` | the name of the skin — the shape other layers are expected to follow | `body` |
| `skeletonFile` | the skeleton file looked for in the mesh's folder | `skeleton.nif` |
| `logFile`, `logLevel`, `logFileLevel` | the log beside the settings, and the two thresholds | `morphbench.log`, `info`, `debug` |

The thresholds that the analyses use are in the same file and are explained where they are used:
the strain and contact ones — `strainThreshold`, `budgetResolution`, `contactRadius`,
`minContact` — with the commands that read them, in [cli.md](cli.md); the sphere margins, the
percentiles and the bundle sizes in [physics.md](physics.md).

## A worked example

One real pass, in the order it actually happened: a custom race body under construction, sixteen
shapes and twenty-eight sliders, with its own skeleton. Nothing here needed the game.

**1. Open it and see what is there.**

```
python mb.py summary malebody_1.nif
```

Sixteen shapes, a `TRIP` morph file beside the mesh, twenty-eight sliders. So far so good: the
build produced morphs at all, which is the first thing that silently fails.

**2. Ask whether anything falls outside its bounding sphere.** Every shape in a NIF carries a
sphere that the game uses to decide whether the shape is on screen. That sphere is computed from
the body at rest, and sliders do not widen it — so a part pushed out by a morph starts blinking out
of view at certain angles, which is the classic "my mod flickers" bug report.

```
python mb.py bounds malebody_1.nif
```

| shape | in file | reach | excess | by what | needed |
|---|---|---|---|---|---|
| genitals | 9.3 | 45.6 | +388% | all=1 | 27.7 |
| fur_tailtip | 17.5 | 50.4 | +187% | worst | 33.5 |
| mouth | 10.7 | 21.8 | +104% | all=1 | 16.4 |
| eyes | 5.8 | 11.5 | +98% | all=1 | 9.5 |
| head | 32.1 | 47.7 | +49% | CLAWHeadEarSize=1 | 41.1 |
| body | 75.9 | 100.0 | +32% | all=1 | 87.1 |

The first line reads: the file says radius 9.3, the geometry under the worst slider combination
reaches 45.6 from that centre — 388% past the radius — and the sphere that would actually hold it
is 27.7, around a different centre. Lines that are fine simply have no `<- widen` at the end.
`--json` adds which *single* slider reaches furthest, and here one slider alone was enough to break
`genitals` without any help from the other twenty-seven. The whole table took about eight seconds.

**3. Write the corrected spheres — into a new file.**

```
python mb.py bounds malebody_1.nif --out malebody_1-fixed.nif
```

The source belongs to somebody else's mod and is never overwritten; everything but the spheres is
copied byte for byte. Spheres are only widened, not shrunk — a sphere wider than needed may have
been widened on purpose for swinging physics — and `--shrink` is there when you do mean to shrink.
Without a morph file beside the mesh the write is refused outright, because then the "needed"
sphere is just the sphere at rest and writing it would achieve nothing.

**4. Look at the thing, to be sure the numbers describe what you think they do.**

```
python mb.py web malebody_1.nif --skeleton skeleton.nif --out check.html
```

**5. Ask how the collision capsules sit.** Hits and touches are computed against invisible capsules
in the skeleton file, one per bone — not against the skin.

```
python mb.py colliders malebody_1.nif --skeleton skeleton.nif --clearance
```

The head came back as *66% of the skin outside* — two thirds of the head's surface lying outside
the capsule meant to represent it — and the foot as 98%. A single capsule is right for something
long: a thigh, a shin, a forearm. A head or a foot is about as wide as it is long, and one capsule
cannot cover it.

**6. Seat the capsules on the skin.** For those two, as a bundle rather than one capsule:

```
python mb.py fit malebody_1.nif --skeleton skeleton.nif --find Head --bundle 14 --split kmeans --out skeleton-fitted.nif
```

```
python mb.py fit malebody_1.nif --skeleton skeleton.nif --find "L Foot" --bundle 3 --split axis --out skeleton-fitted.nif
```

`--split axis` cuts the skin into slices along the bone, which suits limbs; `kmeans` cuts it into
clumps by proximity, which lets a skull, a muzzle and a jaw find themselves. The body in the
skeleton stays one body with the same joints — only its shape changes. Re-running step 5 against
the saved file gave 66% → 28% for the head and 98% → 36% for the foot. `--ppb` prints the same fit
as lines for `PPB_tuning.txt`. Check the [PPB 3 target](ppb.md) before trying
these settings in VR. They need an active slot for the selected skeleton.

This pass was made before the bench read `skeleton.hkx`, and on a skeleton with none beside it:
the capsules were measured and seated on their nodes. On this body that is not a detail — the
ragdoll the game stands them on turns the head and the feet by a right angle, and the seated
capsules came out of the game exactly that far off. The same commands now say so in a line on
stderr; the pass is to be made with the `skeleton.hkx` the game actually uses named outright,
`--hkx "...\skeleton.hkx"`, and then the head's numbers are about the capsule the game will have
([physics.md](physics.md#collision-capsules-the-second-invisible-shell)).

That is the pass. It found a part that would blink and capsules that missed the body by most of
its surface — from a folder of files, without launching Skyrim once.

## Where it is still rough

- The single-file page has no `fetch`, no modules and no external links, and is built to open
  straight from disk over `file://`. That is the design; treat a browser that refuses local files
  as a browser setting to check rather than as a fault of the page.
