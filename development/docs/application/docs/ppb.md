# Editing PPB 3 capsules

Русская версия — [ppb.ru.md](ppb.ru.md).

Open **Physics → Havok → Edit capsules → PPB 3 · NPC capsules** in the local
MorphBench application. The PPB panel uses the Python host. The plain source
editor and its workspace links remain available.

## From a model to an override

1. Open the NPC's winning **PPB skeleton NIF** in the active Data tree. Choose
   the animation skeleton HKX used by the race, usually one directory above
   `PPB`. Check both files independently if the mod manager supplies them from
   different mods. The equipped mesh and its TRI morphs do not select the PPB rig.
2. Expand **Files and skeleton selection**. Discovery looks for
   `SKSE/Plugins/PPB_tuning.txt`, `PPB_skeletons.txt`, `PPB_Settings.ini`,
   `PPB_Skeletons_Added_Race.ini` and `PPB/Choices/*.ini` beside the same
   `meshes` tree. Imported UTF-8 files override matching names. The raw tuning
   editor takes precedence over discovery. Stage or revert any pending text first.
3. Select a right or central child of the existing list. Check its slot, role,
   block, family, sex, race EditorID and skeleton assignment. Automatic selection
   checks the path and the capsule layout. When a shared rig has different
   assignments for each sex, choose the NPC's sex explicitly. Use **Check selection**
   after changing A, B or radius. Numbers are body-local game units at scale 1.
   The NIF layer shows the saved file. The prediction layer follows the
   configuration. The working edit remains separate until you stage it.
4. Choose a destination below. Download **every** changed file before closing
   the page. Staged files are local to this panel. Keep the originals. Restore the
   relative directories in a separate mod and confirm the winning files there.
   Reload the saved files to check them. No button edits an installed mod.

| Destination | Effect |
|---|---|
| **Download NIF** | Saves the edited skeleton. Numeric capsule edits preserve the layout and unrelated bytes in supported NIFs. List membership and numbering stay fixed. A PPB override can supersede this geometry. |
| **Stage for slot** | Prepares `PPB_tuning.txt`. Global tuning needs a matching `sculpt` line and an enabled block. If needed, explicitly authorize adding `sculpt <filename> <slot>` and save `PPB_skeletons.txt` too. A conflicting rule blocks the operation. |
| **Stage for NPC** | Edits `PPB_skeletons.txt` using the local **base** ID and plugin, e.g. `000807:Example.esp`. The same base can have several placed references. New lists use role names, older lists such as the werewolf use zero-based indices. |

Global targeting compares the **file name** of the sex-specific skeleton.
Enabling one slot can activate its other blocks and affect other rigs sharing
that file name. Check the active rules before staging. An applicable `npcCap`
wins over global geometry. Turning off an override does not delete the NIF capsule.
Ambiguous layouts, edits on the left, duplicate keys, missing inputs and changes
to list structure can prevent export. **Copy into editor** copies geometry,
leaving rule activation unchanged.

## Motion and comparison

* On a matching pair, PPB can mirror a right-side write using the HKX ragdoll
  reference. With `capMirrorL` off the other side keeps its own file geometry.
  A missing reference leaves the fallback unverified. The two COM children
  for the hips each have their own address.
* PelvisFollow uses the pelvis rotation relative to COM. The tilt slider
  illustrates this effect. BodyFollow uses the local animation track **before**
  the PPB update. The two endpoints can have different drivers and weights.
* Import a matching `observations.json` from the developer test fixture through
  the same file picker. Select the runtime reference. The slider shows measured
  frames only. The large viewport brings the three layers into the reference
  pose. The XZ, YZ and XY views show motion in game coordinates. Dots represent
  sampled centres. No interpolation is implied.
* Local comparisons use the game scale once. World predictions use the measured
  rigid body frame. PPBT supplies independent endpoints where available. For
  certain older skeletons its exact node lookup fails. The panel then identifies
  the reconstructed Havok points and compares the bounds returned by the shape.
  Detached samples, missing inputs and unstable frames stay separate.
* The comparison checks saved geometry under a supplied pose. It cannot predict
  a fall in advance, prove a collision impulse or identify rendered pixels.
  Live auto-fit, head ratios, clothing, morphs, equipment and actor-specific
  conditions can change a result. The private world switches are informational.
  PCVR's player body, CBPC and FSMP use their own geometry. The PPB 3 runtime
  comparison applies to Skyrim VR.

## Inspect the original dimensions

For both werewolf feet, supply the paths to the PPB skeleton NIF and the
animation HKX. The result describes the file before `sculpt`, `npcCap` and
in-game scaling apply.

```text
mb.py colliders --skeleton "PPB/skeleton.nif" --hkx "skeleton.hkx" --find "Foot" --json
```

## Python entry point

```python
bench.open_skeleton(nif)
bench.open_ragdoll(hkx)
options = dict(bone="NPC R Forearm [RLar]", index=0, discover=True,
               context={"sex": "F", "npc": "000807:Example.esp"})
before = bench.ppb_plan(**options)
bench.collider_set(options["bone"], 0, {"radius": 4.125})
staged = bench.ppb_plan(**options, scope="npc")
text = staged["files"]["PPB_skeletons.txt"]
after = bench.ppb_plan(**options, files={"PPB_skeletons.txt": text})
```

Use complete UTF-8 texts with original line endings. For a global edit use
`scope="globalTuning"`, with `activate=True` only when adding a new rule.
`observations` accepts the extracted JSON object. `actor` is a full runtime
reference ID as an integer. The comparison checks file digests and actor identity.
A successful plan alone does not prove an in-game write.

## Editing an existing tuning document

In the common editor select the NIF capsule and explicitly link the matching
record from the text. This operation copies values between two records in the
same local coordinate frame. It preserves the order, comments, unknown fields,
line endings and UTF-8 BOM. Numeric edits replace only their source spans.
Check targeting separately in the PPB 3 panel.

## Visual source editing

Select a complete source record and link it to the editable capsule selected in the common
editor. Linking starts by copying that record's geometry into the selected capsule in the
working copy. The source status names both ends of the link. It does not claim that PPB would
choose this capsule in the game. Only one link is active at a time.

Move the linked capsule with Shift + left-drag, or drag its centre handle. These moves update
the six endpoint fields in the source. The capsule editor can also change the endpoints and
radius. Editing the active PPB geometry fields updates the capsule immediately. A radius-only
edit leaves the other numeric spans untouched. `Enable`, earlier duplicate assignments and
unrelated records remain separate. The link requires a positive radius and representable
provider values. A rejected edit leaves both text and geometry unchanged.

Unlinking ends synchronization without discarding changes. A successful source
or skeleton replacement, capsule reset, fitting, duplication or removal also ends the link.
It cannot silently move to a renumbered list child. Editing a different capsule does not alter
the linked record. A workspace recipe restores the final values and explicit link, bound to
the original skeleton identity. Export the edited tuning and, if wanted, the scratch NIF to
new files. Neither linking nor exporting changes installed mod files.

For automation, the same facade methods are `ppb_link(capsuleId,bone,index)` and `ppb_unlink()`.
`ppb_state().binding` is null or `{capsule,bone,index}`. While linked, ordinary `ppb_set`,
`collider_set` and `collider_translate` keep the two owners synchronized atomically.

## Supported source subset

The adapter recognizes the case-sensitive form
`cap<Slot>[C<number>]<Parameter> <decimal>` for `Enable`, `AX`, `AY`, `AZ`, `BX`, `BY`, `BZ` and
`R`. Decimal exponents are accepted. Comments or other trailing text remain in place.
The unsuffixed block has index 0. These are the reviewed maximum `C` suffixes:

| Slot | Highest suffix |
|---|---:|
| Hand | C7 |
| Fore | C3 |
| Upper | C5 |
| Head | C34 |
| Spine0 | C12 |
| Spine1 | C13 |
| Spine2 | C27 |
| Neck | C4 |
| Thigh | C9 |
| Calf | C6 |
| Foot | C5 |
| Com | C43 |

Unknown names, `C0`, zero-padded suffixes such as `C01`, and suffixes beyond this table stay
opaque. All eight supported fields must be present and numerically unambiguous for geometry
copying. The current radius must be positive. Missing fields are not filled from compiled
defaults or a previous live reload. Non-finite values, float overflow and numeric-prefix edge
cases such as `1foo` stay opaque and withhold geometry copying for that source group.

PPB's parser has global, case-sensitive keys. A section-looking heading does not establish a
new scope. Repeated successfully parsed keys use the last assignment. The editor retains all
occurrences and marks which field wins. Malformed assignments produce a warning rather than
guessing their meaning. PPB does not strip a UTF-8 BOM: a first command prefixed by the BOM is
preserved but is not treated as active. A BOM before a first comment is harmless to later lines.

The Hand layout is exceptional: `capHandC1` addresses list child 0, `C2` addresses child 1,
and so on. The unsuffixed `capHand` block addresses a single capsule. Other slots use their
unsuffixed block for the main capsule/list child 0 and `C1` for list child 1. A supported knob
does not prove that the selected skeleton contains that child.

## Generated fitting snippets

`mb.py fit ... --ppb` generates new capsule assignments. It does not use the lossless
existing-document editor above. PPB has one global bank addressing exact right-side and
center nodes, not independent left/right banks. Select an exact supported source, for example
`--find "NPC R Thigh [RThg]"`. Bilateral/left-only input and repeated global slots are refused
with an actionable message. The exporter does not choose a winning side or guess `capMirrorL`.
Bones with no PPB slot, such as tails, remain omitted. This conservative command requires the exact
node name. The PPB 3 panel also supports unambiguous anatomical names with a different
bracket suffix on older rigs.

Generated keys require a direct capsule or a known flat list of direct capsule children and
the reviewed child limits above. A one-child Hand list uses `capHandC1`, whereas a direct Hand
capsule uses `capHand`. Editing/exporting an original one-child NIF list preserves that list
topology. Unknown, nested, wrapped or non-capsule original layouts are refused by this text
export. An explicit NIF edit can produce a supported new direct/list layout.

The facade's `collider_local` retains its rounded report `capsules` and adds full-precision
`capsuleGeometry`, effective output `shapeKind` and original/known generated `shapeChildren`.
Text export uses those precise values and round-trips PPB float fields. Invalid, overflowing,
underflowing or nonpositive-radius values are refused. With `--ppb --out`, this validation
finishes before a new skeleton is written. Generated snippets remain source values: runtime
mirroring, auto-fit, actor/sculpt gates and other overrides below still require review.

## Scope and references

The text editor preserves records whether active or inactive. A global
`Enable` above 0.5 allows an override when the slot matches. A zero value
does not disable a separate `npcCap`. Auto-fit can change endpoints.
An exported NIF alone works independently of PPB's VR-only runtime.

The reference is [Precision Physic Bodies 3.0.0](https://github.com/Telord72612/Precision-Physic-Bodies/tree/7cd6f23075cc5ade981e73fce4fee007d1a3bc1e).
See `Tuning.cpp` for parsing, `CapFix.cpp` for selection and mirroring, and
`PpbTouchAPI.h` for runtime observations. See the MorphBench repository under
`development/src/test/game/plugins/ppb3` for the paired controls and measured
coverage of this build.
