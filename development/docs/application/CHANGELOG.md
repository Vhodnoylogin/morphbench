# Changelog

## [0.14.0]

- In [Morphs → Sliders](docs/fields.md), select a vertex on the model, change its XYZ
  offset and save a separate TRI. Existing TRIP body records and full FRTRI003 face
  fields retain their original encoding scale. The tool preserves unrelated fields
  and UV data. Use `fields --tri-out` for the same operation in a script.
- Use Outfit Studio for painting masks, sculpting, smoothing and mixing. These tools
  have left the MorphBench editor. The [recipe migration guide](docs/fields.md#open-older-recipes)
  covers projects created with the previous editor.
- MorphBench sends source changes to Outfit Studio and can invoke BodySlide with
  a preset on a private Windows desktop. Both tools are external, version 6.2.0.
  The build check reads both NIFs and their TRI and verifies the surviving vertices
  and fields after Zap. File inspection and direct TRI edits work without either tool.
- In **Physics → Havok → Local pose**, preview local translation, rotation and
  uniform scale through the node hierarchy. Export a copy of the skeleton NIF
  or replay the recipe with [`nodes`](docs/cli.md). The original collision blocks stay intact.
- The optional [SDK v1](docs/addons.md) method `previews.fields.getMany` reads
  several fields from one preview at the same revision. Plugin state and recipe
  readers reject repeated JSON keys.
- Faster NIF and weight loading, image rendering, field comparisons and capsule
  clearance calculations. The local viewer loads its scripts and styles in two requests.
- Start with an installed 64-bit Python using `python app/mb.py`. The Windows
  archive supplies PyNifly 30.4.0, its NIF reader and an optional local installation
  recipe for NumPy and Pillow. [Launcher v3](docs/install-layout.md) remains compatible.

## [0.13.0]

- Compare linked views in the [morph field editor](docs/fields.md). Paint a feathered
  mask, mirror it, constrain it to an axis and protect joins.
- Save gain, smoothing, mixing, splitting and radial operations in a replayable recipe.
  Check triangle orientation, joins and cross sections at both weights.
- Create a separate BodySlide project from OSP and OSD inputs. Check rebuilt fields
  after Zap. Built NIF and TRI pairs support trial edits on their own topology.
- Python and the `fields` command share the editor's calculations. The optional
  SDK v1 methods read, replace and reset fields on a plugin's own previews.
- TRIP decoding retains small nonzero XYZ offsets and UTF-8 names.
- Fixed intermittent missing controls when the browser fetched several scripts
  from the local server at once.

## [0.12.0]

- **PPB 3.** Edit NPC capsules under Physics → Havok. Check skeleton assignments,
  slot activation and per-base overrides before saving the affected files.
- **Motion.** Inspect each endpoint's follow weights and compare predictions
  with samples from Skyrim VR. The comparison uses the supplied pose and scale.
- **Mirroring.** Use the matching HKX ragdoll reference for paired capsules,
  including the werewolf's feet.
- **NIF.** Preserve unrelated bytes, list indices and distinct end radii when
  editing supported capsule coordinates.
- **Skyrim VR checks.** [The test report](https://github.com/Vhodnoylogin/morphbench/tree/v0.12.0/development/src/test/game/plugins/ppb3)
  covers human and werewolf NPCs. It separates direct PPB measurements from
  reconstructed Havok endpoints and compares the results at recorded poses.
- **Installation.** Keep Launcher v3. [Update Application](docs/updating.md) to use the new tools.

## [0.11.1]

- **Havok.** Fixed saves that failed on some skeletons when an unrelated
  number matched a capsule's block index. Editing a supported, unshared
  capsule now preserves the rest of the NIF byte for byte.
- **CBPC.** An explicit `NPC Root [Root]` entry in `[ColliderNodes]`
  represents the ground. Its values remain editable without drawing
  a sphere at the root. This rule does not affect `[AffectedNodes]`.
- **FSMP.** The joint guide stays visible when the anchor's centre of mass
  has a translation. Rotated offsets still show a warning.
- **FSMP export.** New per-vertex shapes omit `penetration`, which FSMP
  4.1.1 reads on triangle shapes. Imported vertex settings are retained
  and flagged so you can inspect them.
- Keep Launcher v3. See [updating](docs/updating.md) and the
  [SE and VR measurements](https://github.com/Vhodnoylogin/morphbench/blob/v0.11.1/development/src/test/game/fixtures/creature-physics.md).

## [0.11.0]

- Physics now groups Havok, CBPC and FSMP tools with independent layer toggles
  and JSON workspace round trips.
- Use the HKX animation reference to set up FSMP joints while keeping the mesh
  in its NIF pose. Spring limits describe solver inputs.
- Skinning accepts small numerical drift in pose matrices. Collider frames keep
  their strict validation. File visibility follows inherited NIF flags.
- Single-name morph lookup and visibility checks on large shape lists are faster.
- SDK v1 adds scene revisions, complete skeleton matrices, sphere guides, linked
  cameras, indexed geometry snapshots and PNGs for paired previews. Check
  `host.info.capabilities` for support.
- The 7z includes Launcher v3 and Application. When moving from 0.9.x, 0.10.0,
  RC1 or RC2, use the [updater from the new ZIP](docs/updating.md).

## [0.10.0]

- [Search morph names](docs/page.md) by multiple terms and browse 64 sliders per page.
  Hidden values stay active. Orbiting the camera skips unnecessary editor refreshes.
- Preset restore checks the NIF, TRI and resulting geometry before replacing slider values.
  Improved name lookup, multi-slider CLI input, strain and bounds calculations.
- The [workspace](docs/workspace.md) processes numeric edits in batches without taking
  intermediate document snapshots. Added `physics_update`, `physics_edits` and `has_morph`.
- Select [HTTP response fields](docs/http.md) with `?fields=edits,sliders`.
  Default responses and version 1 recipes keep their existing formats. Fixed capsule
  selection in PPB transfers. Use numeric indices. Booleans no longer select a capsule.
- The [SDK](docs/addons.md) exposes `MorphbenchAddon.morphs.get()`, `.set(values)`
  and `.reset()` over the existing v1 plugin protocol.
- Keep Launcher v3. Use the [updater](docs/updating.md) to migrate from 0.9.x.
  Extracting over a previous version can leave stale translations behind.

## [0.9.1]

- Aim the standalone viewer at a saved focus sphere and replay it with `--focus-sphere`.
- Restore the previous sliders and vertices when a single or paired plugin preview update fails.
- Build reproducible Application ZIPs from the same source and packaging toolchain.
- Expose source identity and model-root geometry to plugins and support scoped ZIP downloads.
- Keep FSMP mesh-bound rest guides separate from skeleton WORLD observations.

## [0.9.0]

- Follow a mesh's declared BODYTRI when opening it and in the default catalogue.
  Keep exact morph data in the browser and save presets with the loaded NIF/TRI
  hashes and full coefficients.
- Measure large and tiny Float32 offsets accurately in morph statistics and physics reports.
- Preserve untouched native Havok capsule fields and list structure during export.
  Mark wrapped shapes, spheres and filtered lists read-only.
- Use provider Float32 values for FSMP limits and CBPC weight interpolation.
  Show FSMP guides only for supported XML locations and joint frames.
- Identify FSMP and CBPC by file extension, keep the original download name,
  and require validation before downloading pending source edits.
- Preserve original line endings when validating source without a text edit.
- Reject malformed saved-project bone identities atomically before preview calculation.
- Enable Physics configuration/range inspection in the workspace.
- Edit source-preserving CBPC numeric settings, full nested bone names and sphere/capsule
  source values. Preview its spheres and capsules on supported rest-node frames from the
  browser, CLI and HTTP API, with explicit status for unresolved placements.
- Keep numbers outside the provider's finite float range editable without drawing them.
  Respect later sections that set a nondefault scale on the same node.
- Preserve only explicit skeleton overrides when selecting a different model.
- Apply the same compressed archive limit to plugin folders and ZIP packages.
- Keep readable plugins listed when another plugin has malformed deeply nested metadata.
- Keep small nonzero morph displacements in bounds analysis and round exported NIF radii outward.
- Keep undelimited numeric source text intact and omit FSMP guides outside the provider float range.
- Refuse Application builds whose selected sources differ from the declared Git commit.
- Preserve weight recipes and reject negative contact radii while keeping Colliders/PPB unchanged.
- Keep numeric-looking FSMP identities read-only, withhold unresolved template ranges,
  and retain field read-only/minimum controls after replacing source documents.
- Search physics parameters by their readable body/constraint group names.
- Keep all Ranges records and overlays visible after filtering a body in Configuration.
- Distinguish source reference requests from unresolved provider projection, including old
  saved documents, and expose derived rest-node joint pivots for both bodies.
- Report requested versus fitted capsule counts and coverage of all selected vertices in
  the `fit` CLI, including partial bundles.
- Show the FSMP XML links in the loaded NIF separately from the open preview document.
- Keep the open FSMP XML and applied edits when changing models in the browser, with its original model identified.
- Resolve skin weights by the original NIF bone blocks when PyNifly returns shortened names.
- Export a physics evidence report with source hashes, mesh weights, applied morphs, rest frames and an optional reference to a game trace.
- Use the same TRI selection for direct opens and the catalogue. Match face morphs to compatible
  mesh shapes, and refuse truncated TRI files.
- Reject slider batches that would overflow Float32 vertex coordinates. Restore the previous
  browser value when an edit is rejected.
- Keep capsule indices distinct. Export numeric edits on supported nested Havok lists with
  their hierarchy and materials intact. Prevent operations that would replace that hierarchy.
- Keep surrounding FSMP XML whitespace during edits and reject new FSMP/CBPC values outside the provider float range.
- Retain the active plugin across overlapping rescans, and keep the mesh filter in sync with its checkbox.
- Close abandoned HTTP responses without attempting another reply on the disconnected socket.
- Accept Application ZIPs with explicit entries for the Root Builder parent folders.

All notable changes to morphbench. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the numbering follows
[Semantic Versioning](https://semver.org/).

What counts as a breaking change here is wider than it looks. The command line and the `--json`
output are an interface other people build on: a renamed column, a dropped field, a changed
default, an exit code that means something new — each of those breaks a caller silently. Those
go in a major release, and nowhere else.

Эта страница на русском: [CHANGELOG.ru.md](CHANGELOG.ru.md).

## [0.8.8] — 2026-11-02

- Search meshes by filename/path in the left sidebar, with live filtering and Enter to open a unique match.
- Distinct workspace tabs and stable per-plugin colours, shared with the inspector and separate Plugins menu.
- Model selection stays on the left, including during independent plugin previews.
- Automatically discover and enable new compatible folders/ZIPs in Morphbench/plugins; keep explicit disabled state across restarts.
- Load plugins by folder/ZIP path through the menu, CLI or HTTP; refresh the folder without restarting.
- Reopening the active workspace preserves its frame; explicit reload, bounded asset checks and stale-frame guards improve loading recovery.
- Removed the built-in Body Slots tab and experimental entry branding; its future UI belongs in a plugin.
- Browser API v1 and preview linkage remain unchanged. No CLAW-specific controls are included.
- Reuse Launcher v3 unchanged; this release updates the native-free Application package.

## [0.8.0-slots.1] — experimental, unreleased

- Separate Body Slots authoring archive, identified in the launcher and page.
- A visible **Open Slots authoring** button uses the existing `slots_mode` action.
- Retains authored JSON/package bytes, local variants, replayable session recovery and the existing mesh-inspection commands. No third-party reference meshes or game/runtime support claims are included.

## [0.8.7] — 2026-11-01

- Restore Morphbench window/taskbar icons and report incomplete launcher arguments instead of silently exiting.
- Introduce Launcher v3: the native EXE only starts bundled Python, forwards arguments,
  waits and returns its exit code. Move the window, options, diagnostics, discovery and
  server ownership into the updateable Application. Retain released v1/v2 adapters.
- Declare host protocol compatibility separately from Runtime API/ABI. Upgrade
  Application before installing v3; keep settings and plugins across updates.
- Centralize staged editing sessions and pure recipe/add-on validation. Isolate nested
  default settings between Config instances and remove the redundant state mixin module.
- Preserve fitted capsule geometry in recovery recipes and skeleton exports; keep
  repeated edits within the shared browser/server replay budget.
- Reject malformed Unicode in add-on metadata, oversized capsule radii and conflicting
  update parent paths. Handle Windows case-only renames of owned Application files.
- Reduce duplicate mesh analysis, document export and browser validation work. Release
  navigation still enables only Morphs and Colliders; Physics and Body Slots stay disabled.

## [0.8.6] — 2026-10-31

- Release Launcher v2 with bounded child execution, concurrent output draining, cancellation and safe window closure.
- Move installation/settings discovery into the Application-owned bootstrap protocol v1; retain stable versioned server adapters.
- Replace exact Runtime-byte binding with API v1 / CPython 3.12 Windows x64 ABI compatibility; continue verifying each Runtime inventory independently.
- Preserve Launcher v1 compatibility; the first upgrade uses the newly extracted updater, then later compatible Launcher updates need no Application rebuild.
- Keep user archives runtime-only, with brief installation and immutable source notices. Settings and plugins remain user-owned.

## [0.8.5] — 2026-10-31

- Package new installations as `root/Morphbench/launcher`, `app` and `plugins`.
  Kezyma's Root Builder is optional for MO2 installation; manual installation and
  existing flat tool folders remain supported. Cross-layout updates require a new folder.
- Locate a complete Application in the game root when the unchanged Launcher v1
  starts from a separate MO2 mod source. Keep all original Runtime bytes unchanged.
- Preserve settings, plugins and native dependencies across Application updates,
  including the narrow application-owned launcher bootstrap/translation overlay.
- Add independent add-on previews with orientation links, generation-pinned model
  payloads and isolated cameras. Existing main-view APIs remain compatible.
- Add user-confirmed JSON/XML exports and embedded WebAssembly for sandboxed add-ons.
  Exports default to 1 MiB; an explicit host setting permits up to 32 MiB. Prepared
  files expire after five minutes and download object URLs after one minute.
  Add-on filesystem, network and native-code privileges remain unchanged.

## [0.8.0] — 2026-10-30 (split packages and add-ons)

Application keeps version **0.8.0** for this publication; its required Runtime is **v1**
(`runtime-1-win64`). Both packages are required for a first installation.

- Clarified the public download name **Morphbench Launcher v1** for the unchanged Runtime v1
  archive and its version independent of Application 0.8.0. Both Nexus packages are Main Files,
  with Application Primary. Manual and mod-manager downloads are supported; archives downloaded
  to MO2 Downloads must be manually extracted into one standalone tool folder, not installed as Data mods.
- Added separate Runtime and Application packages while keeping the flat installation layout
  and the legacy full-release build. Runtime reuses existing launcher/dependency bytes and
  records exact file hashes; Application pins that Runtime and inventories its own files.
- Added a local Application updater with verification-only checks, install locking, backups
  and interrupted-update recovery. It preserves Runtime, settings, launcher state, add-ons
  and unknown user files, refuses modified owned files and removes only owned obsolete files.
- Documented first installation, Application updates and fresh-folder migration from a legacy
  full archive in English and Russian. Runtime changes require separate review; stable hashes
  do not establish antivirus or Nexus clearance.
- The split avoids reuploading unchanged EXE/native dependencies and repeating quarantine
  review for those binaries with each Application update. Runtime uploads remain subject to Nexus
  security checks and may require quarantine review; native dependency or security changes require a new Runtime.
- Added browser add-on API v1: inspector tabs, model selection, geometry/scene snapshots,
  existing morph controls and view controls. Add-ons stay separate local packages.
- Added tab-session JSON state, explicit same-ID add-on updates while disabled, immutable
  package generations and generation-pinned SDK requests/assets. Application updates preserve
  installed add-ons; browser session state is not durable project storage.

## [0.8.0] — 2026-10-29

- Reorganized the browser into Morphs and Colliders modes with a shared model list and
  inspector. Physics and Body Slots tabs are disabled for this release; their script APIs
  and saved data remain available for development.
- Added visual capsule selection and translation, numeric endpoint/radius editing,
  duplication/removal, reset, source-pinned recipes and export to a new skeleton NIF.
- Added source-preserving PPB tuning import/edit/export and explicit live links between
  a selected tuning record and an editable capsule. Runtime PPB overrides and auto-fit
  still require validation in the game.
- Unified skeleton and PPB capsule editing in the Colliders inspector. Source loading,
  record association and saving share the selected capsule; advanced source controls remain
  available. Old PPB-tab links and recipes open Edit capsules. Geometry and export formats
  are unchanged.
- Fixed standalone skeleton loading and framing when the NIF has no renderable mesh.
- Added static NIF visibility diagnostics and an independent inspection policy for locally
  or ancestrally hidden shapes. This does not evaluate game controllers or camera culling.
- Fixed Windows launcher argument quoting for directory paths ending in a backslash.
- Preserve a one-child `bhkListShape` when exporting an edited capsule, keeping its
  runtime child address stable.
- Generate PPB snippets only for supported source nodes and shape layouts, with correct
  Hand child numbering; refuse ambiguous mappings before writing any requested NIF output.
- Keep browser edit recipes within the complete replay budget, including setup and
  linked-document actions, so accepted edits remain reloadable and exportable.
- Trimmed unused Blender UI modules and native dependency build files from the bundle;
  retained runtime modules, licences, user documentation and launcher rebuild sources.
- Excluded repository-only AI/developer instructions from the end-user bundle; development
  guidance remains linked from the documentation.

## [0.7.1]

- Offline audit on 2026-10-03: refuses existing NIF outputs, including hardlink aliases;
  keeps cylinder end rings inside fitted capsules; retains partial FRTRI morphs; bounds
  over the corner cap are conservative, and an undersized sphere with a wrong centre is repaired.
- Release preflight checks the launcher, dependency contents and Python ABI before staging.
  Bundle notices describe the actual selected contents; wheel metadata and licences are retained.
- The standalone project starts at the repository root. Entry points, documentation, tests
  and build scripts no longer require an outer `morphbench/` module folder. Python imports
  and the release archive layout stay the same.
- The local Windows bundle was checked on CLAW male/female NIF/TRI and XP32 HKX, including
  new NIF output, PNG/HTML and a live MO2 launch with merged Data.
- On 2026-10-10 the owner accepted the visual comparison of the human fixture in Morphbench
  and Skyrim VR: the enlarged left-thigh capsule appears in the same area and interacts in game.
  The control/marker fixture and paired-view recipe remain in the repository, outside the release bundle.
- Documented the running server's HTTP API for automation.

## [0.7.0] — unreleased

First public release. The number is deliberately well short of `1.0.0`. Everything below works
and is covered by the test suite, but the suite only proves the workbench agrees with itself:
the shape of the command line and of the `--json` output has not yet met anyone else's habits,
and nothing it writes has yet been through a Skyrim session. The releases between here and
`1.0.0` are what that meeting costs. From `1.0.0` on, the command line and the `--json` output
are frozen.

### What it does

- **Reads** a `.nif` with the `.tri` beside it and answers in numbers: which sliders are dead,
  what a slider tears, how far the geometry reaches, how much of the skin a collision capsule
  actually covers.
- **Writes** two things, each into a new file, never over what it read: corrected bounding
  spheres and fitted collision capsules.
- **Stands the capsules where the game does.** A body in `skeleton.nif` hangs on a node, but
  the game stands it on a bone of the ragdoll kept in `skeleton.hkx`, and on some bones the two
  part by up to a right angle. The workbench reads that file — the container through PyNifly,
  the skeleton, the mapper and the ragdoll on top — and fits, measures and draws every capsule
  in the frame the game uses. Both widths of the file are read: the 32-bit one of the original
  edition and the 64-bit one of Special Edition and VR. Without the file it says so, on stderr
  and on the page, instead of drawing on the nodes as if nothing were missing.
- **Shows** the result three ways — a console table, a PNG frame, and a page in the browser with
  the sliders live. Every button on the page is a facade call with the same name, so any session
  is reproducible from the command line; the page prints that command line at the bottom.
- **Runs under Mod Organizer 2** through `morphbench.exe`, so it sees the merged `Data` of the
  whole build rather than one mod's folder. Launching it twice does not start a second server:
  the second launch hands its path to the first.

### The shape of the answers

This is the part other people build on, so it is written down rather than left to habit, and
`tests/test_contract.py` holds it in place: a key that moves fails a test rather than a stranger's
script.

- **Two exit codes.** `0` — the command answered. `2` — a refusal: one line on stderr and
  nothing at all on stdout, so a caller can tell a refusal from an empty answer. A file that is
  not a mesh, a mesh with no morph file beside it, a mesh that is not open yet: all of these are
  refusals, not faults of the program.
- **Somebody else's mesh does not bring the program down.** 600 files of the build - doors,
  trees, effects, armour stands, things nobody wrote the workbench for - were read, listed and
  measured for their spheres: 599 answers and one refusal, and that one is right - a file of
  the Oblivion era, and the refusal names its format version instead of leaving the brackets
  empty. Two kinds of shape that used to end the reading are answers now: one with no vertices
  at all, and one with no texture coordinates - the geometry a particle system emits from,
  four such files in this build - since nothing of the workbench looks at coordinates.
- **One word for writing.** Every command that writes takes `--out`. `bounds --write` and
  `fit --save` go on working, because links and scripts written before the spelling was unified
  should not become wrong.

### Known limits

- Windows only. The workbench itself is plain Python, but the launch window is WinForms and
  PyNifly's parser is a Windows DLL.
- What is written into a `.nif` has been read back by instruments other than the one that wrote
  it. The bounding sphere: by a parser of our own that does not use PyNifly, and by **NifSkope**,
  an independent implementation in C++, which shows the same 54.1682 in the same field. The
  collision capsules: by that same parser, agreeing with the workbench on all 126 numbers to
  within half a thousandth of a game unit. Neither has yet been opened **by the game**, and that
  is the check nothing here can stand in for.
- **Swinging physics is not in this release.** Bone chains and the SMP and CBPC settings written
  from them are built, checked and translated, and held out of the command line all the same:
  they go out with the release that brings swinging physics to the mod they were written for.
  Nothing here simulates anything either way — whether a chain swings well is decided in the
  game, and no measurement outside it can say.
