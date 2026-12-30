# The command line

Inspect a NIF and TRI, including sliders, strain, bounds and collision capsules.
Use [`fields`](fields.md) to read vertex offsets, patch a TRI copy, replay edits, export a separate
BodySlide project and check the resulting build.

`mb.py` is the whole of that. Two things are true of every command here:

* **Every command takes `--json`.** The tables are for reading; `--json` is the same answer
  as data, so a check can live in a script and a result can be compared between two builds.
  The key works before or after the command name: `mb.py --json shapes body.nif` and
  `mb.py shapes body.nif --json` are the same call.
* **PPB 3 capsules.** Use `colliders` for the NIF geometry. For activation
  rules, settings export and comparisons with Skyrim VR measurements, use
  [the Havok panel or the Python method `ppb_plan`](ppb.md).
  The [browser page](page.md) also supplies a `mb.py render` command for
  ordinary rendering options.

New here? Read [quickstart.md](quickstart.md) first — it walks the first hour. This file is
the reference: every command, every option, what comes back.

## The shape of a call

```
python mb.py <command> <mesh.nif> [options]
```

Run commands that use `mb.py` from `development/src/main/application/`.
From a structured release's `Morphbench` directory,
replace `python mb.py` with `.\launcher\python\python.exe .\launcher\mb.py`. Existing flat
installations use `.\python\python.exe .\mb.py`. The command arguments are unchanged.

The morph file is picked up beside the mesh on its own — the same name, or the name without
the weight suffix `_0`/`_1`. The skeleton is picked up the same way: `skeleton.nif` in the
same folder (the name is the `skeletonFile` setting), and after it the `skeleton.hkx` of the
same name beside the skeleton — where the game stands its bodies. All three can be named
outright when they lie somewhere else.

| Option | Takes | What it does |
|---|---|---|
| `nif` | a path | the mesh to open. Required, except on `colliders`, `fit`, `render`, `sheet` and `web` |
| `--tri` | a path | the morph file, when it is not beside the mesh or is named differently |
| `--skeleton` | a path | the skeleton the collision capsules are read from |
| `--hkx` | a path | the `skeleton.hkx` the ragdoll is read from, when it is not beside the skeleton; see [Collision capsules](#collision-capsules) |
| `--json` | — | the same answer as data instead of tables |

`fit`, `render`, `sheet` and `web` also take the mesh from the catalogue instead of a path:

```
python mb.py render --entry 42 --root "D:\...\Data" --out frame.png
```

`--entry` is the number `catalog` prints, or the path from the root as a name; `--root` is
the folder that numbering belongs to (under MO2 it defaults to the game's `Data`, which is
where every mod of the build is visible at once).

Commands such as `env`, `catalog` and `serve` can run without a mesh. Use `nodes` and `colliders` with a standalone skeleton.

**Exit codes.** `0` — the command answered. `2` — a refusal: the mesh is not there, the key
was written wrong, the skeleton is missing. A refusal is one line on stderr (`command:
what is wrong`), not a traceback, because a script has to be able to read it. There is no
third code: a command either answered or refused. A command that answered can still leave one
line on stderr, in the same form: the capsules standing on their nodes for want of a
`skeleton.hkx` ([Collision capsules](#collision-capsules)). Stdout is untouched by it.

**Language.** Messages, help and column headings come from `locale/<language>/`, chosen by
the `language` setting (`auto` follows the system). The environment variable
`MORPHBENCH_LANG` overrides the setting — that is the door for a run that must not depend
on the machine it is on. See [localisation.md](localisation.md).

**Pairs of numbers that start with a minus are written with an equals sign:** `--pan=-5,3`,
`--look=-10,5`. Without it argparse reads the value as another option.

---

## What is in this file

### `summary`

What is open: the mesh, the morph file and its format, the counts, the skeleton, and the
extent of the whole body.

```
python mb.py summary body.nif
```

No options of its own. `--json` returns one object: `nif`, `tri`, `triKind`, `shapes`,
`vertices`, `bones`, `morphs`, `skeleton`, `colliders`, `ragdoll`, `bounds` (`min`/`max`).
`ragdoll` is where the bodies were stood (see [Collision capsules](#collision-capsules)), or
`null` with no skeleton open.

### `shapes`

The parts of the mesh, one line each: vertices, triangles, bones, how many sliders touch
this part, and its extent.

```
python mb.py shapes body.nif
```

No options of its own. `--json` gives a list of `{name, vertices, triangles, bones, morphs,
bounds}`.

### `bones`

Which bones hold how many vertices, heaviest first. Useful before anything to do with
physics: a bone holding eight vertices is not going to swing anything.

```
python mb.py bones body.nif --find Thigh
```

| Option | Takes | What it does |
|---|---|---|
| `--shape` | a part name | count only within that part; all of them otherwise |
| `--find` | a substring | only bones whose name contains it, case ignored |

`--json` gives a list of `{bone, vertices}`.

### `morphs`

What each slider actually does: how many vertices it moves, by how much at most and on
average, and the box those moved vertices sit in.

```
python mb.py morphs body.nif --morph CLAWPawSize
```

| Option | Takes | What it does |
|---|---|---|
| `--morph` | a slider name | one slider; all of them otherwise |
| `--shape` | a part name | one part; all of them otherwise |

`--json` gives a list of `{shape, morph, vertices, maxShift, meanShift, bounds}`.

### `empty`

Sliders that exist in the file and move nothing.

```
python mb.py empty body.nif
```

This is one of the two silent breakages. A slider that moves nothing looks perfectly
healthy in every tool that only lists names; in the game it is a control that does not
work. `--json` gives the same rows `morphs` does — `{shape, morph, vertices, maxShift,
meanShift, bounds}`, with `vertices` at 0, the shifts at 0 and `bounds` at `null` on every
one of them — and an empty list when there is nothing wrong. The table shows only the two
columns that carry anything.

### `missing`

The other silent breakage: the sliders the recipe promised and the file does not have.

```
python mb.py missing body.nif CLAWNeck CLAWEars CLAWPawSize
```

The names are positional and there can be any number of them. `--json` gives a plain list
of the names that are not in the file — empty when every one of them is there.

---

## What the morphs do to the surface

### `strain`

Edge strain: by how much the length of an edge changes under the morph. Zero means the
part moved as a whole and kept its shape. A large value means one end of an edge moved and
the other did not — the surface is stretched, or torn. The worst edges give a box, so the
answer says where exactly, not only how badly.

Three different questions live under this one command.

**One slider, or all of them one at a time:**

```
python mb.py strain body.nif --morph CLAWPawSize --amount 1.0
```

**A set of sliders at once** — the offsets add up, the way they do in the game:

```
python mb.py strain body.nif --slider CLAWTorsoBreastSize=1 --slider CLAWTorsoChestSize=1
```

**Every pair of sliders**, to find the combinations that tear worse than either half:

```
python mb.py strain body.nif --pairs --by gain --top 20
python mb.py strain body.nif --pairs --only ArmsFore --only ArmsBiceps
```

| Option | Takes | What it does |
|---|---|---|
| `--morph` | a slider name | one slider; all of them otherwise |
| `--amount` | a number | the value the slider is set to; `1.0` by default |
| `--threshold` | a number | the stretch at which an edge counts as torn; `strainThreshold` (0.25) by default |
| `--slider` | `NAME=NUMBER` | a value in the set; repeat the key for each slider. `--morph` and `--amount` do not apply in this mode |
| `--pairs` | — | walk every pair of non-empty sliders at `--amount` |
| `--only` | slider name | Restrict the search to these exact names. Repeat for each slider. |
| `--top` | a number | how many of the worst pairs to show; `10` by default, `0` for all of them |
| `--by` | `max` or `gain` | how the pairs are ordered: by the strain together, or by what the pair adds over the worse of the two alone |

Why `--by gain` matters: ordered by strain, the top of the table fills with every pair that
contains the single worst slider, and their gain is zero — they tell you nothing you did
not already know from the single-slider run. The gain is what the *combination itself*
brings.

`--json`: the single and set forms return `{shape, edges, maxStrain, p99Strain,
overThreshold, threshold, worstBounds}` rows, with `morph` (a name) in the single form and
`sliders` (an object of name to value) in the set form. `--pairs` returns
`{a, b, amount, maxStrain, overThreshold, shape, maxA, maxB, gain, threshold}`.

### `budget`

For every slider, the value at which it first crosses the strain threshold. A binary search
within `sliderRange`, to a precision of `budgetResolution`.

```
python mb.py budget body.nif --threshold 0.25
python mb.py budget body.nif --only ArmsFore
```

| Option | Takes | What it does |
|---|---|---|
| `--threshold` | a number | the strain threshold; `strainThreshold` by default |
| `--only` | slider name | Restrict the search to these exact names. Repeat for each slider. |

This turns "the amplitudes are deliberately overblown, we will pull them back later" into a
table of numbers. The tearing sliders come first, by increasing limit — that is the order
to work in. `--json` gives `{morph, limit, maxAt, shape, threshold, high}` and, where the
slider range runs below zero, `limitLow`. A `limit` of `null` means the slider does not
tear anywhere within the range, and `maxAt` says how far from the threshold it got.

### `layers`

Whether the outer layers follow the skin. The skin moves by its own morph and a fur layer
by its copy of it; if the copy has a smaller amplitude, or is missing, the layers come
apart and the body shows through.

```
python mb.py layers body.nif --morph CLAWBelly --adjacent
```

| Option | Takes | What it does |
|---|---|---|
| `--morph` | a slider name | **required**: which morph to judge the layers under |
| `--base` | a part name | the part the layers are following; `baseShape` (`body`) by default |
| `--adjacent` | — | only the layers lying over skin that actually moves — the ones obliged to follow |

`--base` is not a nicety. A seam patch between two fur layers does not lie on the skin at
all, and asking about it against the body gives zero contact and a meaningless verdict; ask
about it against the layer it stitches (`--base fur_belly`).

`--json` gives `{morph, base, baseMax, follower, followerMax, ratio, missing, contact,
adjacent, expectedMax}`. `ratio` is the layer's amplitude against the skin's; `contact` is
the share of the layer's vertices sitting over moved skin; `adjacent` says whether that
share passed `minContact`; `expectedMax` is how far the skin right underneath moved — which
is how far the layer should have moved.

### `binding`

Which bones own the vertices a morph moves, and which bones it moves only part of. The
second list is where the surface stretches: a morph that moves one part of a bone and
abandons the other pulls the skin like a glove over a paw.

```
python mb.py binding body.nif --morph CLAWPawSize --shape body
```

| Option | Takes | What it does |
|---|---|---|
| `--morph` | a slider name | **required** |
| `--shape` | a part name | which part to look at; `baseShape` by default |

`--json` returns one object with two lists: `touched` (`{bone, share}`) and `leftBehind`
(`{bone, leftBehind}`).

---

## Bounding spheres

### `bounds`

Every part of a mesh carries a sphere — a centre and a radius — and the game uses it to
decide whether the part is in view. It is built at export time from the body **at rest**,
and morphs do not widen it. A detail a slider pushes outside that sphere disappears when
the sphere leaves the frame, while the detail itself is still on screen. That is the flicker
this command explains.

```
python mb.py bounds body.nif
```

| Option | Takes | What it does |
|---|---|---|
| `--shape` | a part name | one part; all of them otherwise |
| `--margin` | a number | the margin over the radius needed, as a factor; `boundsMargin` (1.01) by default |
| `--out` | a path | write the corrected spheres into a **new** mesh file (`--write` still accepted) |
| `--shrink` | — | when writing, also pull spheres in to the size needed; without it a sphere is only ever widened |

Writing over the source is refused: the mesh belongs to someone else's mod, and edits travel
as a mod of their own. A sphere that already covers everything is left alone, and a sphere
wider than needed is kept — a wide sphere is sometimes deliberate, for fur under swinging
physics, and the core has no way of knowing that. `--shrink` says you mean it.

```
python mb.py bounds body.nif --out "out\body.nif"
```

`--json` gives `{shape, block, vertices, morphs, needed, file, reach, excess, state, single,
singleReach, overCap, ok}` per part. `reach` is how far the geometry goes from the centre of
the sphere in the file under the worst set of sliders, `excess` is how much further that is
than the radius as a fraction, `state` names the set to blame and `single` the one slider
that carries it furthest alone. `overCap` counts vertices touched by more sliders than
`boundsCornerCap` — those receive a conservative bound rather than an exact walk. With
`overCap` zero the answer is exact; otherwise `state: "worst"` can describe the bound,
not a reproducible slider combination. `--out` returns `{saved, shapes, kept, rows}`.

What the numbers mean and why the walk is exact: [physics.md](physics.md).

---

## Local node pose in a skeleton copy

```text
mb nodes skeleton.nif --find Pelvis --json
mb nodes skeleton.nif --recipe node-edits.json --json
mb nodes skeleton.nif --recipe node-edits.json --out pose.nif
```

```json
{"sourceSha256":"<SHA-256>","edits":[{"block":17,"translation":[-1,2,0],"turn":[0,0,5],"scale":1}]}
```

Inspect the NIF first. Substitute the source hash and block number from the first result, or save the recipe from **Physics → Havok → Local pose** in the local server. Block IDs belong to one specific file. The middle command previews the same bytes that the last one writes. The output path must be new.

Each node may appear once. All three properties are optional, with at least one per edit. Translation sets local XYZ in game units. Scale sets a positive uniform factor. A turn uses degrees about local axes, post-multiplying the stored rotation by Rz · Ry · Rx. A reflected or sheared basis keeps its original axes and cannot take a turn. Positions include every ancestor. Angles are relative to the original file, including after several previews.

The tool patches only the selected transforms in an SSE/VR skeleton. It checks the header, hierarchy, native local matrices and source hash. Skinning, animation, HKX, body-local capsule data and physical constraints remain unchanged. The lines in the viewer compare file poses. They make no prediction about an animation or a physics solver overwriting the result at run time.

## Collision capsules

A body in `skeleton.nif` hangs on a node, but the game stands it on a bone of the ragdoll, and
where that bone lies relative to the node is written in `skeleton.hkx`
([physics.md](physics.md#collision-capsules-the-second-invisible-shell)). Every command here
reads it — the `.hkx` of the skeleton's name beside the skeleton, or the one `--hkx` names —
and looks, measures and fits where the game will put the capsules. When there is no such file,
or it cannot be read, the capsules stay on their nodes and `colliders`, `fit` and a picture with
`--colliders` say so in one line on stderr; the usual cause is a `skeleton.nif` of one mod over
the `skeleton.hkx` of another:

```
python mb.py fit body.nif --skeleton "CLAW\...\skeleton.nif" --hkx "XP32\...\skeleton.hkx"
```

A file named with `--hkx` that is not there, or is not a skeleton of this kind, is a refusal:
it was asked for by name.

### `colliders`

The capsules in the skeleton: where they stand, what kind they are, and — with
`--clearance` — how they sit against the skin at the current sliders.

```
python mb.py colliders --skeleton skeleton.nif --find Thigh
```

| Option | Takes | What it does |
|---|---|---|
| `--find` | a substring | only bones whose name contains it |
| `--clearance` | — | also measure the capsules against the skin; needs a mesh as well |

The mesh is optional here — the capsules stand on their own. `--clearance` is the exception
and says so: it compares them with skin, so it needs a body.

```
python mb.py colliders body.nif --skeleton skeleton.nif --clearance
```

`--json` gives `{bone, kind, physics, ragdoll, capsules}`, and with `--clearance` a
`clearance` object on each: `{bone, points, worst, deepest, mean, outside}`. `ragdoll` is how
far the game stands the body from its node — `{ragdollBone, turn, shift}`, the turn in degrees
and the shift in game units — or `null` when no ragdoll bone is known for it; the table prints
it beside the body wherever it is not zero. A distance is negative
inside the capsule, so a large `outside` share and a large `worst` mean the capsule does
not reach the skin and a hand will pass through the body; a very negative `deepest` means
it sticks out of it.

### `fit`

Fit the capsules to the skin at the current slider values. This is the reason the workbench
touches colliders at all: the body is deformed here, every vertex is known, so the fit can
be worked out exactly instead of being guessed at in the game.

```
python mb.py fit body.nif --skeleton skeleton.nif --slider CLAWTorsoBreastSize=1
```

| Option | Takes | What it does |
|---|---|---|
| `--find` | a substring | only bones whose name contains it |
| `--percentile` | a number | the share of points that must fall inside the radius; `colliderFitPercentile` (90) by default |
| `--bundle` | a number | request N capsules by splitting the selected skin points into groups |
| `--split` | `axis` or `kmeans` | how to cut it — slices along the bone's axis, or clusters by proximity; `bundleSplit` by default |
| `--out` | a path | write a **new** skeleton file with the capsules as they now stand (`--save` still accepted) |
| `--ppb` | — | also print the settings lines for Precision Physic Bodies |
| `--slider` | `NAME=NUMBER` | a slider value; repeatable — this is the pose being fitted to |
| `--only` | names, comma-separated | which parts of the mesh count as skin |
| `--entry`, `--root` | | take the mesh from the catalogue instead of a path |

A percentile rather than the furthest point, because one vertex sticking out would blow the
capsule up on its own. `--out` always writes a new file, for the same reason `bounds
--out` does. `--ppb` prints lines for `PPB_tuning.txt`. Bones with no PPB slot,
including the tail and fingers, are skipped. In PPB 3 the matching `sculpt`
rule must allow the write. Check it in [the PPB panel](ppb.md).

The command requires exact right-side or centre node names. For generated snippets,
select a supported source such as `--find "NPC R Thigh [RThg]"`; bilateral/left-only rows and
duplicate slots are refused rather than overwritten. Hand lists use `C1` for child 0, while a
direct Hand capsule uses the unsuffixed block. Only a known direct/flat-capsule layout within
the reviewed PPB child limits is exported; arbitrary wrapped or nested original shapes are
refused. Full-precision float values are used. With `--out --ppb`, PPB validation finishes
before writing the new skeleton. See [PPB source scope](ppb.md#generated-fitting-snippets).

The fit drops groups with fewer than `bundleMinPoints` points (12 by default, minimum 4).
The text output shows the actual/requested count for bundles. A partial bundle keeps only
capsules from the accepted groups. Its coverage is measured across **all** selected points,
including those in discarded groups. The points include the chosen morphs in the file pose.

`--json` returns `{fitted: [...], ragdoll: {...}}` with `saved` and `ppb` when requested.
Every row includes `bone`, `points`, `fitted`, `requestedCount`, `count` and `clearance`.
If any capsules were fitted, the row also includes `was`, `wasCount`, `now` and `capsules`.
`clearance` reports signed distances in game units and the fraction of input vertices
outside the proposed bundle (0–1), as in `colliders --clearance`. A fit with no capsules
reports `count: 0` and `clearance: null`.
The capsules are in their body's own frame, as the file keeps them. `ragdoll` says which frame
that was: `{state, file, reason, bones, unmatched}` — `state` is `read` (the ragdoll of `file`,
`bones` of it), `absent` (no `.hkx` where `file` says it was looked for) or `unreadable`
(`reason` says why), and `unmatched` lists bodies the ragdoll has no bone for, which stayed on
their nodes.

---

## Looking at it

### `focus`

Aiming the camera, in numbers. With one of the three keys it prints where the camera would
look and how wide; with none of them it lists everything it could be aimed at.

```
python mb.py focus body.nif --bone "L Finger"
```

| Option | Takes | What it does |
|---|---|---|
| `--bone` | a name or substring | a bone, or every bone matching — `L Finger` is the whole left paw |
| `--morph` | a slider name | the region that morph moves |
| `--shape` | a part name | one part of the mesh |

`--json` gives `{name, centre, radius}` for a target, or `{shapes, bones, morphs}` — three
lists of the same — when no key was given.

### `render`, `sheet`, `web`

Three commands, one set of view options. `render` writes one PNG, `sheet` writes several
views into a folder, `web` writes the viewer page as a single self-contained HTML file that
opens from disk with no server behind it.

```
python mb.py render body.nif --out frame.png --view quarter --colour strain --morph CLAWPawSize
```

```
python mb.py sheet body.nif --out shots --views front,side,below
```

```
python mb.py web body.nif --out page.html
```

`--out` is required on all three: a path to a file for `render` and `web`, a folder for
`sheet`.

| Option | Takes | What it does |
|---|---|---|
| `--view` | `front`, `side`, `back`, `top`, `below`, `quarter` | a preset angle from the `views` setting |
| `--look` | `turn,lift` in degrees | an arbitrary angle; write `--look=-10,5` for negatives |
| `--colour` (`--color`) | `shade`, `bone`, `morph`, `strain` | how the surface is coloured; `shade` by default |
| `--morph` | a slider name | which morph `--colour morph` and `--colour strain` are about |
| `--slider` | `NAME=NUMBER` | a slider value; repeatable |
| `--only` | names, comma-separated | which parts to show |
| `--zoom` | a number | the zoom factor |
| `--zoom-at` | `zoom,x,y` | zoom towards a point: the point as fractions of half the shorter side of the frame from the centre, right and up |
| `--pan` | `right,up` in model units | shift the frame; write `--pan=-5,3` for negatives |
| `--size` | `WIDTHxHEIGHT` | the size of the frame, e.g. `900x900` |
| `--light` | `camera` or `world` | light behind the camera, travelling with the shot, or fixed in the world |
| `--light-dir` | `x,y,z` | direction to the source — camera axes (right, up, towards the viewer) under `--light camera`, world axes otherwise |
| `--light-power` | `ambient[,diffuse[,fill]]` | the three strengths; `fill` is the counter-light that keeps shadows from going blind |
| `--focus-bone` | a name or substring | aim at a bone |
| `--focus-sphere` | `x,y,z,radius` in model coordinates | restore an unnamed focus from the viewer |
| `--focus-morph` | a slider name | aim at what a morph moves |
| `--focus-shape` | a part name | aim at one part |
| `--colliders` | — | draw the collision capsules over the body; needs a skeleton |
| `--bumper` | — | and the movement cylinder, which is about four times the size of the body |
| `--entry`, `--root` | | take the mesh from the catalogue instead of a path |

`sheet` has two more: `--views` (a comma-separated list of presets; all of them by default)
and `--prefix` (the start of each file name; `view` by default, giving `view-front.png`).

The options are applied in a fixed order, not in the order you type them, and two pairs
overlap: `--look` is applied after `--view`, and `--zoom-at` after `--zoom`, so in each pair
the second one wins. The focus keys are applied before the angle, so aiming and turning
combine rather than cancel.

`--json` returns `{saved, view, sliders}` for `render` and `web`, and `{saved: [paths]}` for
`sheet`. The `view` object is the whole state of the view — angle, zoom, pan, colouring,
visible parts, light, focus — and it is the same object the page shows at the bottom of its
panel. That is the loop: click something on the page, copy the line it prints, run it here.

The page `web` writes is built from real files — `web/page.html`, `web/style.css` and the
scripts under `morphbench/` — folded into one. The server hands the same files out separately
so an edit shows on reload; `web` inlines them so the result can be mailed or dropped next
to a report. Both shapes are put together by `morphbench/gui/assets.py`, and the load order of
the scripts is declared once, in `PageAssets.SCRIPTS`. What the page itself does is
[page.md](page.md).

---

## Where we are running, and what is there

### `env`

Whether this process is under Mod Organizer 2, which games are visible, and what the browse
root falls back to.

```
python mb.py env
```

Being under MO2 matters: there the game's `Data` is the whole build, every mod of it
overlaid, and that is the only place a body as the game actually assembles it can be read.
Outside MO2 a folder has to be named.

`--json` gives `{insideMo2, dataRoot, games, catalogRoot, candidates}`.

### `catalog`

The meshes under a folder, numbered, with the morph file matched to each. The walk does not
open the files — it matches by name — so it is fast over a whole build.

```
python mb.py catalog --find femalebody
```

| Option | Takes | What it does |
|---|---|---|
| `root` | a path (positional) | the folder to walk; the game's `Data` under MO2, or `catalogRoot`, by default |
| `--all` | — | list meshes with no morph file as well |
| `--find` | a substring | only paths containing it |

The numbers this prints are what `--entry` takes. `--json` gives `{index, name, nif, tri,
kind, folder, file}` — `name` being the path from the root, `folder` and `file` the same
path split in two.

### `serve`

A page with the list of meshes on a local port, so a body can be picked without restarting
anything.

```
python mb.py serve
```

| Option | Takes | What it does |
|---|---|---|
| `--root` | a path | the browse root; the same default as `catalog` |
| `--nif` | a path | a mesh opened right away |
| `--tri` | a path | its morph file |
| `--host` | an address | `serveHost` (127.0.0.1) by default |
| `--port` | a number | `servePort` (8767) by default |
| `--all` | — | list meshes with no morph file as well |
| `--no-browser` | — | do not open a browser |
| `--parent` | a process id | the server leaves when that process does |
| `--status` | — | ask whether a server is up at this address |
| `--stop` | — | stop the running server |

**The command is idempotent, and that is deliberate.** With no keys it brings a server up.
If one is already up at that address it does not start a second: it hands that one the
browse root — under MO2, the `Data` this process sees through the overlay — and opens the
page. So the same command works whether or not anything is running, and the rule lives in
one place rather than in every caller. A server that is up but was started *outside* MO2
cannot see the build's meshes, and handing it an MO2 root is refused in words rather than
silently.

`--parent` exists because a window killed outright — Task Manager, a crash, a logout —
does not get to stop its server. Without a watch the process would sit there invisible:
the port taken, its view of the build already stale, and the next run would quietly attach
to it. With a process id the server waits on that process properly and releases the port.

```
python mb.py serve --status
```

```
python mb.py serve --stop
```

`--status` also says what *this* process sees, which is the useful part when the two differ:
a server up outside MO2 and a command run inside it will disagree about the root, and the
status makes that visible instead of leaving you to guess why the list is empty.

`--json` on a start gives `{started, url, root, insideMo2}`; on a handover, `started` is
`false` and `handed` carries what the running server accepted. `--status` gives `{state,
url, insideMo2, root, meshes}` — and, when the server is ours, the `dataRoot` it sees —
plus `hereInsideMo2`, `hereDataRoot` and `hereCandidates` for
this process; `state` is one of `free`, `ours`, `busy` (another program has the port) or
`slow` (something answers the connection but not the request, so who it is cannot be told).
`--stop` gives `{stopping, url}`.

The `morphbench.exe` window beside these does the same things with buttons, and it computes
nothing of its own: every button is one of these calls, and it learns the address and the
environment from `serve --status --json` rather than from defaults of its own. Starting it
from MO2 is how the server comes to see the build. See [quickstart.md](quickstart.md) for
the MO2 setup and [building.md](building.md) for how the window is built.

---

## Settings behind the defaults

Wherever an option above says "from the settings", it means `morphbench.json` next to the
code, written from the built-in defaults on the first run. Nothing adjustable sits in the
code as a number. The keys the command line leans on are `strainThreshold`,
`budgetResolution`, `sliderRange`, `boundsMargin`, `boundsTolerance`, `boundsCornerCap`,
`baseShape`, `contactRadius`, `minContact`, `skeletonFile`, `colliderFitPercentile`,
`bundleSplit`, `catalogRoot`, `serveHost`, `servePort`, `views` and `language`. An option
always outranks the setting, and only for that run — `--percentile` does not write anything
back to the file.

The full list is in the comments of `morphbench/config.py`, which are the authority.

## `workspace`: collider and source editing

Use `--ppb-config PPB_tuning.txt` to import PPB tuning independently of `--physics-config`.
`--ppb-out new.txt` writes edited PPB text to a new path; `--session-out edits.json` preserves
source and actions. Replay via `--recipe edits.json --ppb-out another.txt`. `--action` accepts
`ppb_replace`, `ppb_set`, `ppb_to_collider`, `ppb_from_collider`, `ppb_link` and `ppb_unlink`, with the same arguments as
the [HTTP workspace](http.md). Transfers require explicitly chosen records and a skeleton;
source-only edits need neither mesh nor game. Existing input/output guards apply.
See [PPB scope](ppb.md) and the [workspace guide](workspace.md).

Write a physics evidence report to a new JSON file. Specify the same NIF, TRI and skeleton
as the test scene. Repeat `--slider` to apply several TRI values; a replay should supply those
values again alongside its workspace recipe.

```text
python mb.py workspace body_1.nif --tri body.tri --skeleton skeleton.nif --physics-config motion.xml --slider Breast=0.5 --parity-out evidence.json
```

The report records loaded source hashes, NIF shape and skin bone blocks, weights, morph
records per shape and authored skeleton transforms in world and parent-relative coordinates.
The mesh node graph keeps its own block IDs and parent chain separately from the external skeleton.
It includes the exact UTF-8 physics text and the text of any edits, with separate hashes.
Block IDs identify records within the reported NIF hash. A difference between `wrapperLabels`
and `nodeName` exposes a name discrepancy in the reader. Morph deltas are fingerprinted
as little-endian int32 indices followed by little-endian float32 XYZ offsets.

Use `--runtime-evidence trace.json --runtime-stage mixed --runtime-animation paused` to
reference an external observation. Stages are `provider-read`, `provider-write`,
`scene-observer` and `mixed`. Animation states are `running`, `paused` and `mixed`.
An omitted value means unknown. The trace is linked by SHA-256. Its measurements and
the supplied labels require independent verification. CBPC registration and hand contact
remain unverified. Even with a trace, `runtimeChecks.cbpcEventPoseAlignment` stays
`unverified`. The editor does not link event delivery to the pose at the solver step.
The CBPC report records `offlineChecks.cbpcSpatialFit` as
`authored_rest_preview` when at least one record has a resolved rest placement, or
`no_resolved_geometry` otherwise. Check each record for endpoints and placement status.
Paths are local to the machine.

## `slots`: offline anchor placement authoring

`python mb.py slots --project author.json --recipe session.json --out edited.json --package edited.bslots --json` replays the same named `slots_*` facade actions used by the Slots UI. `--action` accepts one `{method,args}` JSON object and may be repeated. `--provider` starts a new empty project when no author JSON is supplied. An optional mesh and `--skeleton` enable numerical reference-pose preview; authoring/export needs neither. JSON output contains `{project,effective,preview,saved}`. Author JSON and packages contain author defaults; recipe overrides affect only the effective offline preview. Outputs must be new files and cannot overwrite inputs. See [slots.md](slots.md) for actions and limits.

`web` and `serve` also accept `--mode mesh|slots` and `--slots-project author.json`; the default is mesh inspection. `serve` accepts `--skeleton` on a new server. A running server can open `/?mode=slots` and import JSON through the self-contained page; no HTTP mutation routes are added.

## Local add-ons

`mb.py addons --json` lists installed local packages. `--install <ZIP>` installs disabled;
`--enable <id>` and `--disable <id>` persist activation. `--update <ZIP>` explicitly replaces
an already installed, disabled package using the manifest's `id` and leaves it disabled.
The four action flags are mutually exclusive. No model is required.

```text
python mb.py addons --disable scene-inspector --json
python mb.py addons --update <package-folder>/scene-inspector.zip --json
python mb.py addons --enable scene-inspector --json
```

Installation with an existing ID still returns `alreadyInstalled`; updating a missing ID returns
`notFound`, and an enabled target returns `updateRequiresDisabled`. Version strings are opaque
labels, with no semantic-version ordering. A successful install/update creates a new opaque
`generation`, included in the package entries of `{apiVersion:1, addons:[...]}`. Registry v2
selects immutable generations through an atomic state pointer and retains previous bytes without
automatic garbage collection. New binaries read legacy v1 registries; older binaries reject v2.
Browser add-on session data remains a separate tab/origin-scoped SDK facility; these commands
do not read, replay or reset it.

Package updates and tab-session data are part of API v1, available since Application 0.8.0.
Application 0.8.5 also includes independent previews, prepared JSON/XML exports and embedded
WebAssembly support. Check the connected host's capabilities before using these additions;
`apiVersion:1` alone does not establish their availability. See [the contract and neutral example](addons.md).
