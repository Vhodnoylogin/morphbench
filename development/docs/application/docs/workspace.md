# Editing workspace

Russian: [workspace.ru.md](workspace.ru.md).

This workspace enables **Morphs** and **Physics** (Havok, CBPC, FSMP), including
keyboard navigation. **Body Slots** has no built-in tab: its future interface will be a
plugin. Old links to unavailable modes open Morphs.
A second row holds the current mode's tabs. Models and parts stay on the left, the 3D view
in the centre, and the current inspector on the right. Choose **Havok**, **CBPC** or **FSMP** to edit.
The inspector checkboxes control visibility independently. Show all three at once or
hide individual layers without dropping their edits.

| Tab | Preview | Separate download |
|---|---|---|
| Havok | Translucent capsules with square endpoints. Rings identify the selection | Skeleton NIF and optional PPB settings |
| CBPC | Pink contact shapes with dots at the centres for the chosen weight | TXT |
| FSMP | Green crosses at joint origins and supported motion limits. Dashed guides use mesh frames | XML |

**Save all · JSON** includes skeleton edits, capsule selection, PPB settings and link,
one CBPC and one FSMP document with their edits, preview weight, active tab and layer visibility.
Apply or discard pending text edits first. Load the same original skeleton and choose
**Open JSON** to resume. Model and skeleton files remain external. Download the individual
files for use in game. Save skeleton edits before changing skeletons. Use a separate morph preset.

[Placement](slots.md) scripted APIs remain available.

Enabled plugins are full workspace tabs in the same top navigation, marked **Plugin**.
Their persistent colours also identify their inspector and their entry in the separate
**Plugins** menu in the header. The menu loads a plugin by its full folder/ZIP path and
toggles installed plugins; it does not replace the active workspace. Compatible packages
placed in `Morphbench/plugins` load and enable automatically. A manual disable survives
refresh and restart. **Refresh folder** finds newly copied packages without restarting.
The model picker stays on the left even while a plugin opens independent previews.
A plugin's selection does not change the model's core mode or expose withheld tools.

Use **Search meshes** above the left model list to filter by part of a filename or path.
Search ignores case, accepts either slash direction and matches all space-separated words.
Typing does not open a file. Enter opens a unique match; otherwise choose from the filtered
list. Clear the field to restore the catalogue. The query survives opening another model.

Havok offers **Edit capsules** and **Display**. Skeleton geometry and PPB settings use
the same capsule editor; PPB is a source of settings, not a separate editing mode. Old links
and saved recipes that select the former PPB tab open Edit capsules while retaining their data.

`bench.workspace_modes()` keeps the existing keys. `colliders` opens Havok and `physics` serves CBPC and FSMP. `workspace_mode()` and numeric
CLI/HTTP operations retain their existing scripted contract, including experimental modes.
Opening their saved recipes in the browser keeps the data and returns navigation to Morphs.

Start a local viewer with an explicit mesh and skeleton:

```text
python mb.py serve --nif body.nif --skeleton skeleton.nif --mode colliders
```

Use **Morphs → Sliders** for the existing morph controls and **Display** for view settings.
After changing models, confirm the selected skeleton, especially when you named one explicitly.
When a NIF under a `meshes` folder declares a single `BODYTRI` path, Morphbench opens that
loose TRI rather than guessing from the NIF's filename. The Model section shows the source
of the TRI and reports a missing or ambiguous declaration. A nearby TRI for a detached mesh
is available for inspection. If a NIF whose TRI has a different name is absent from the fast
catalogue, enable **and without morphs** to find it. An explicit `--tri` selects the file to inspect.
The session's **Same frame** command uses the full morph coefficients. **Download preset**
saves the complete coefficient vector and the SHA-256 of the loaded NIF and TRI.
**Open preset** replaces the vector on the same pair of files, including a neutral preset.
`python mb.py workspace BODY.nif --recipe PRESET.json` replays the same preset from the CLI.
To compare the result in-game, apply those coefficients through the active morph provider
and verify the effective values and asset paths there.

## Collision capsules

In **Physics → Havok → Edit capsules**, choose a capsule from the list or **Alt + click** on its
projected surface. **Shift + left-drag** selects the capsule under the pointer and moves it
in the camera plane. The selected capsule also has a central circular handle that can be dragged
without Shift. An empty Shift-drag leaves the scene unchanged. Change the camera angle to move
along another plane. Edit endpoint coordinates and radius in the inspector, then apply.
The numeric endpoints and translation actions use the
Havok body's local frame, in game units; that frame can differ from the skeleton node frame.
If a placement frame is missing or degenerate, the numeric fields still edit the local
capsule. The editor withholds world placement, fitting and clearance for that body.

Duplicate a supported capsule, remove a bundle member, or reset the capsule edits. A body must
retain at least one shape. Unsupported shapes remain read-only. The view shows the selected
capsule's endpoints; dragging currently translates the whole capsule. Endpoint and radius edits
use the numeric controls.

Download the edit recipe to continue later. **Download skeleton NIF** needs the local server;
it replays the recipe against the original skeleton and downloads a new NIF. Capsule recipes
bind the skeleton's path and SHA-256, so a different or changed source is rejected. The same
recipe can produce a new NIF through the CLI without a browser.

## Capsule sources and saving

In **Physics → Havok → Edit capsules**, the source and saving controls also open an existing
`PPB_tuning.txt`. Keep the capsule selected in the common editor and choose the source record
to associate with it. There is one NIF capsule selection for the picture and the source controls.
The record association stays explicit: the editor does not guess a matching bone, side or list
child, and incomplete or ambiguous source records cannot supply geometry.

Link the chosen record to the selected capsule for continuous visual editing. This first copies
the source geometry into the working capsule. Then use the same drag gesture and endpoint/radius
controls as for skeleton-only editing; active source-number edits also keep text and geometry
synchronized. `Enable` remains independent. The source status identifies the explicit pair.
Unlinking keeps the edits and ends synchronization. Resetting or changing the capsule list,
fitting, or replacing either source ends it too; workspace recipes restore it.
See [the PPB workflow](ppb.md#visual-source-editing).

Advanced source controls retain supported numeric fields, raw text and one-way geometry copying.
Import and unlinked numeric source edits do not apply geometry implicitly. Copying preserves
`Enable`; it does not activate an override. Save the edited tuning to a **new file**, export a
new skeleton NIF when needed, or retain the source and edits in a workspace recipe. Comments,
unknown commands, duplicates and line endings are preserved.

The common editor shows the NIF and working geometry. Expand **PPB 3 · NPC capsules**
to resolve global and per-base rules, inspect left-side mirroring and drive weights,
or compare the selected capsule to recorded VR poses. The panel has its own staged
files. Download these before leaving the page. See [the PPB guide](ppb.md).

```text
python mb.py workspace --ppb-config PPB_tuning.txt --ppb-out edited-tuning.txt --session-out edits.json
```

Opening a skeleton-only NIF from the model list now loads that exact file as a skeleton and
shows its available capsules. A NIF without surface geometry no longer produces invalid page
data. Explicitly associating another skeleton with an open body still preserves the body.

## Physics configuration

Under **Physics**, choose **FSMP → Open XML** or **CBPC → Open TXT** in **Configuration**. Raw XML/TXT
import and **Validate and apply text** need the local server. Import parses the supplied text;
it does not read an installed provider or write a game file. A saved workspace JSON contains
the normalized documents and edits and can reopen in a standalone HTML viewer without a server.

The FSMP tab shows explicit FSMP XML links attached to the loaded NIF scene.
They remain visible before an XML is imported. Open a preview document explicitly.
The viewer compares the imported filename with the names in the links. Windows
or MO2 path resolution and runtime binding require separate verification.

For a `per-vertex-shape` in FSMP 4.1.1, adjust `margin` and the bone's
`margin-multiplier` to change the contact surface. The radius of a sphere
declared on a bone is a separate setting. FSMP reads `penetration` for
`per-triangle-shape` only. Imported vertex shapes keep this field with
a warning. New vertex shapes omit it.

For example, a vertex with a single weight of 1, `margin=0.8`,
`margin-multiplier=0.5` and a bone scale of 1.2 has a radius of 0.48 game
units. When comparing two such surfaces, use the sum of both radii.
The position at collision detection depends on the pose and velocity at
that physics substep. The final pose of the frame can give a different gap.

When switching models in the same browser tab, the open FSMP XML, CBPC TXT and applied
edits follow the session. If the new NIF differs, the panel identifies the
model that was open at import. The ranges still preview the open document.

Choose a body/constraint group or filter the parameter list, then edit finite numeric values.
Numeric edits replace only the original number spans. UTF-8 input, including a BOM, CRLF line
endings, comments, ordering and unknown blocks, is retained. Names and conditions stay opaque;
duplicate display names have separate source IDs. DTD/entity declarations, malformed XML and
oversized inputs are rejected. Nonfinite source numbers are preserved with a warning and are
excluded from evaluation. Numeric-looking provider names, collision tags and frame-reference
flags remain read-only; use the Source panel for a deliberate structural edit.

The **Source** panel lets you deliberately change the text. Validation and application replace
the document baseline, including any structural changes you made. Download the edited XML/TXT
using the imported filename, or download the workspace JSON to preserve the original document
and numeric edits for replay. Apply pending Source edits before downloading either file.

Applying Source without typing retains the authoritative exported text, including its
original line endings. Deliberate textarea edits establish a new baseline with the
browser's LF line endings. Numeric controls continue to preserve original source spans.

In **Physics → FSMP → Ranges**, supported FSMP generic constraints show nominal configured limits at
the supplied rest node frames. Linear axes/boxes are in the provider's configured units;
angular arcs are visual glyphs in radians, with a visual radius. Preview compares limits
in Float32. A lower limit above its upper
limit means an unconstrained axis; equal limits mean a locked axis. Missing limits, unresolved
defaults/inheritance (including external `template` references) and unsupported frame or constraint semantics warn and withhold the
affected preview. Patterns that require expansion withhold the ranges. Translating the
center of mass leaves the node-local joint frame unchanged. For comparison with a measured
rigid-body frame, subtract the local center-of-mass translation from the joint origin
before applying actor scale. If the anchor's center-of-mass transform includes a rotation
or cannot be resolved, only the range table is shown. A transform on the partner body leaves the
nominal guide at the authored anchor. Skeleton frames take priority. When a driver exists
only in the selected mesh, its unique rest transform including the authored file root can
supply a dashed guide. `mesh_guide` gives the source block, NIF digest, XML declaration,
origin and axes. Its `mesh_lines` overlay is separate from skeleton `world_origin` and
`lines`. This requires the original mesh path and bytes, one matching XML declaration
by filename, and a unique valid driver. Reimport old XML documents to bind the digest.
CBPC continues to use skeleton nodes.

`declared_linear_stiffness`, `declared_linear_damping` and `declared_linear_equilibrium`
show the authored XYZ vectors. The matching `declared_angular_*` fields show the angular
vectors. All follow numeric edits. Missing declarations have no entry. An incomplete or
repeated declaration is shown as `null`. Reimport XML to populate these fields in an older
workspace. Measure effective solver values, placement and motion in game.

`requested_linear_reference` describes the source `useLinearReferenceFrameA` request;
legacy `linear_reference` is a deprecated alias for that request. Neither identifies the
solver's effective basis. `effective_linear_reference` is therefore `null`: importing XML
does not identify an installed provider. Old saved documents retain their source bytes and
gain the explicit request/effective distinction when reopened.

The reviewed FSMP 4.1.1 adapter uses Bullet Spring2: false leaves the XML bodies unswapped,
while true swaps their roles. Spring2 projects the joint displacement through its effective
frame A inverse. A source request labelled B is consequently not proof of frame-B projection.
See the pinned [FSMP adapter](https://github.com/DaymareOn/hdtSMP64/blob/e52ad960048c14e637d14fcbd65314ca017fc3b8/src/hdtSkyrimSystem.cpp#L1174),
[Spring2 wrapper](https://github.com/DaymareOn/hdtSMP64/blob/e52ad960048c14e637d14fcbd65314ca017fc3b8/src/hdtSkinnedMesh/hdtGeneric6DofConstraint.cpp#L4)
and [Bullet 3.25 projection](https://github.com/bulletphysics/bullet3/blob/3.25/src/BulletDynamics/ConstraintSolver/btGeneric6DofSpring2Constraint.cpp#L591).

`rest_node_joint_frames.a/b.matrix` derives the common authored rest joint frame in each
supplied node's coordinates; unavailable/unsupported nodes return `null`. For identity
`frameInA` with B one local Y unit from A, the derived B pivot is `(0,-1,0)`, not B's origin.
A moving pivot must be transformed with its node before measuring displacement. These are
derived rest **node** frames, not observed Havok bodies or stored solver constraints.

#### FSMP animation reference pose

Open the skeleton NIF and its HKX, then import the XML in **Physics → FSMP**.
The default is a same-stem HKX next to the skeleton. Select a different file
in the open dialog, with `--hkx` or with `bench.open_ragdoll(path)`.
Under MO2, automatic discovery sees files accessible through the virtual Data
folder. Skyrim can also open an HKX stored only in a BSA. In this case
`fsmp_reference.state` can read `absent` even when the game uses the file.
Extract that HKX into a separate folder and select it explicitly. Check the
filename and SHA-256 against the actor’s animation skeleton. Keeping the copy
outside Data avoids changing which resource the game reads.

FSMP 4.1.1 temporarily applies the animation reference pose by bone name during
setup. MorphBench computes this pose separately, preserving NIF locals on
unmatched nodes. The green point and axes stay in the original NIF pose. The
optional amber ring projects the partner's calculated pivot back onto the
same NIF. Displayed skin, skeleton, other physics layers and exported XML stay
unchanged. One HIMBO pair differed by 0.523 game units. This varies by file pair.

In `physics_envelopes("fsmp")`, `fsmp_reference` reports status, filename,
SHA-256 and matching bone counts. For supported `frameInA` and `frameInB` joints:
* `rest_node_joint_frames` keeps the original NIF frames. `setup_node_joint_frames`
  gives rigid node-local A/B frames in XML order before center-of-mass conversion
  and actor scaling.
* `setup_on_nif.origin` locates the ring. `side`, `shift_gu` and `turn_deg` describe
  the partner, local translation distance and angle relative to NIF-only setup.
* A mesh-only node retains its `mesh_guide`. A separate `attachment_setup` is
  possible for an unambiguous mesh root → shared parent → new child. It assumes
  FSMP attaches the child under the matching skeleton node. `parents` identifies
  the parent and block, and `nif_origin` locates the attached anchor. The nested
  frame fields and `setup_on_nif` compare poses after this attachment.

Unavailable poses, hierarchies or bindings omit the affected predictions.
Check the actual attachment in game. Use both measured joint frames for
comparison. These estimates do not establish solver motion or contact.

CBPC collision source preserves full names such as `NPC L Hand [LHnd]`, sphere/capsule
numbers, `&` endpoint joins and `|` weight-0/weight-100 pairs. Open the TXT in Configuration,
then use **Ranges** to see its spheres and capsules at the selected actor weight (0–100).
The weight interpolates endpoints and radii in Float32 using the public CBPC source’s
formulas before applying the loaded skeleton's rest-node transforms. It leaves mesh
geometry and exported source unchanged.
The browser and API expose local endpoints and world endpoints for resolved records.
Missing or unsupported frames and unresolved declaration contexts retain their status and show
no shape in the viewport. A Configuration group filters its fields and wireframe. Ranges lists
all records, independently of the Configuration filter.
CBPC reserves `NPC Root [Root]` in `[ColliderNodes]` for the ground reference.
The editor keeps its local numbers editable and omits the world collider.
This rule requires an explicit collider declaration. It does not apply to an
`[AffectedNodes]` entry or an isolated geometry snippet.

For an offset player sphere on `NPC` in the tested Skyrim VR setup, use
the third-person transform for comparison. The two player roots can
share an origin and have different rotations. Check a point away from
the origin. Verify the transform separately for hands and custom nodes.

CBPC dynamic parameters remain raw settings. Offset clamps are neither final displacement nor
direct angle limits. Linear/rotation factors, forces, actor selection, collision response
and provider integration are not evaluated. Neither mode runs a solver or predicts actual
motion amplitude, contact or stability. In Physics, meshes with complete weights and
bindings are shown in the skeleton's rest pose after morphs. Morphs retains the original
mesh axes. The editor does not replay live animation or ragdoll motion. After a fall
the live Havok body and the scene node can occupy different poses.

CBPC status `resolved` confirms a coordinate calculation. If a visible sphere has
no effect in game, check the provider's node registration. For a male actor with
`MalePhysics=0`, check how your CBPC version filters `[AffectedNodes]` names
containing `Thigh`, `Calf` or `Breast`. The NIF filename alone cannot establish
actor sex or effective settings.

When comparing with a game trace, pair hand and receiver readings by time.
Check the actor and collider set, then retain both timestamps and the gap
on either side of event delivery. The receiver can move while the hand stays
still. The last gap describes a single pose and cannot establish whether
contact occurred at any point in the interval. Identifying the solver step
requires solver data. The CBPC delivery frame alone cannot provide it.

### Check the editor without running the game

Save this diagnostic example as
`physics-ranges.xml` outside the installation, then open it in
**Physics → FSMP → Configuration → Open XML**, with a human skeleton containing
`NPC Spine1 [Spn1]` and `NPC Spine2 [Spn2]`. This is a diagnostic example, not a game preset.
Open **Ranges** to see its translation box and angular guides. In **Configuration**, filter
`linearUpperLimit.x`, change `5` to `15`, and leave the field: the box should extend along one
axis while the body remains still. Mass and damping changes have no animated preview.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!-- Diagnostic editor example only. Not a game preset: do not install it in Data.
     Requires a human skeleton with NPC Spine1 [Spn1] and NPC Spine2 [Spn2].
     Change linearUpperLimit.x from 5 to 15 to see the static range extend. -->
<system>
  <generic-constraint bodyA="NPC Spine1 [Spn1]" bodyB="NPC Spine2 [Spn2]">
    <linearLowerLimit x="-5" y="-5" z="-5"/>
    <linearUpperLimit x="5" y="5" z="5"/>
    <angularLowerLimit x="-0.3" y="-0.3" z="-0.3"/>
    <angularUpperLimit x="0.3" y="0.3" z="0.3"/>
  </generic-constraint>
</system>
```

Download the changed configuration, reopen it, and check that the intended parameter changed
while comments and unrelated settings remain intact. For CBPC, open a TXT with endpoints specified
at both weights. Compare the preview at 0, 50 and 100, then edit one radius and confirm the expected
change to the wireframe and export. Verify actual provider registration, motion and contacts in game.

## Replay without the UI

The `workspace` command prints JSON and accepts a configuration, a saved recipe, repeated
`--action` JSON objects and a final `--mode`. It uses the same facade operations as the page:

```text
python mb.py workspace --physics-config physics.xml --kind fsmp --mode physics --session-out session.json
python mb.py workspace --recipe session.json --config-out physics-copy.xml
python mb.py workspace body.nif --skeleton skeleton.nif --recipe capsule-edits.json --skeleton-out edited-skeleton.nif
```

Use `--kind cbpc` for TXT. `--config-out`, `--skeleton-out` and `--session-out` require distinct
new output paths; they do not overwrite inputs or existing files. A session has
`format: "morphbench-workspace"`, `version: 1`, `source` and an `actions` array. Each action has
exactly `method` and `args`, for example:

```json
{"method":"physics_set","args":["f12",0.5]}
```

The optional browser field `physicsView` stores the selected format and layer visibility.
Each format in `actions` has a `physics_replace` followed by its own `physics_set` actions.
The active document comes last when loaded. CLI `--config-out` exports the last document.
In Python and JavaScript, pass `"fsmp"` or `"cbpc"` to `physics_state`, `physics_edits`,
`physics_export` or `physics_envelopes` to inspect a document without switching editors.

Use field IDs from the document's `fields` after `physics_replace`. A new import can
associate the same IDs with different settings. Address capsules by bone name and
zero-based index. Version 1 recipes, CLI and HTTP share the [action list](http.md).
A rejected batch preserves the previous editable state.

In Python, `bench.physics_update({field_id: 0.5})` applies all supplied ID/value pairs
together and returns one detached document state. The standalone page model uses
`bench.physics_update({[fieldId]: 0.5})`. In both, `bench.physics_edits()` returns a
copy of just the numeric FSMP/CBPC overrides. Keep using a sequence of `physics_set`
actions in version 1 recipes.

`bench.has_morph(name)` checks one name. `bench.set_sliders(values)` merges values.
For full replacement pass `replace=True` in Python or a second argument
`{replace: true}` in JavaScript. Replacing with an empty mapping resets all values.
Plugins use the [SDK](addons.md).

The [HTTP API](http.md) offers the same bounded action replay and returns configuration text
or new skeleton bytes. Browser edits are local until you submit their recipe; reading server
state does not collect unsent browser edits. Neither the CLI nor HTTP automation needs a GUI.

For a standalone viewer, use `python mb.py web body.nif --skeleton skeleton.nif --mode physics --out workspace.html`,
then open its saved workspace JSON. Raw configuration parsing and NIF download still require
the local server, or the equivalent CLI operation.
