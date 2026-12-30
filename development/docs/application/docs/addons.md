# Browser plugins

Russian: [addons.ru.md](addons.ru.md).

This document describes API **v1**. The package-update and session-state extensions shipped in
**Application 0.8.0**. **Application 0.8.5** adds independent previews, prepared file exports
and embedded WebAssembly support. The published Application 0.8.0 baseline does not provide
these extensions. Check the connected host's capabilities before
using them; `apiVersion:1` alone does not establish their availability.
Install Application with a compatible **Morphbench Launcher** as described in
[the installation guide](install-layout.md). An add-on is a local HTML/JavaScript/CSS package
that adds an inspector tab to the server-backed viewer. Its controls appear beside the host's
model view; independent previews can occupy that stage without replacing the main model's state.
Self-contained HTML exported by `mb.py web` does not activate add-ons.

V1 supports browser add-ons only. It has no Python imports, native plug-ins, backend hooks,
installer scripts, vertex editing API or game integration. A separate mod can maintain its own
add-on against the public interface without adding that mod's formats or calculations to Morphbench.

## Install, update, enable and disable

Place a compatible plugin folder (with `addon.json` inside) or ZIP directly in
`Morphbench/plugins`. New packages are discovered and enabled when the host first reads
its plugin registry. Open **Plugins** in the header for the separate management menu:
**Refresh folder** discovers new drops, and **Load and enable** accepts the full path to
a folder or ZIP anywhere on the machine. It copies a validated snapshot into managed
storage; later edits to the source do not silently update it. The menu also offers ZIP
upload and an explicit update control. Files are never opened in a native file dialog
unless you choose the optional upload control yourself.

Each enabled compatible plugin has a coloured **Plugin** workspace tab. The same stable
colour marks its inspector and menu entry. Select **Open workspace** or its tab to use it.
Opening the menu preserves the current frame and its unsaved controls. Model selection
remains on the left, including during independent plugin previews.
Reselecting the current tab preserves its iframe and unsaved controls. **Reload plugin**
explicitly recreates the frame and its previews. Model changes still reload the host page;
the selected plugin is restored if its generation is enabled and compatible. A missing or
disabled plugin opens the manager with a visible diagnostic instead of an empty workspace.
Automatic discovery, path loading and the menu's new-package ZIP upload enable the new
package. An explicitly disabled plugin stays disabled after a rescan or restart. Low-level
`--install`/binary install requests retain their disabled-by-default contract; successful
explicit updates stay disabled too. Selecting a plugin tab loads its entry page; disabling the active package in
that viewer unloads the frame and removes its tab. Closing an add-on tab's inspector does not
undo changes already applied to the main preview. Independent previews described below are
disposed with their owning frame.

Package files and enabled state are per-machine data in the configured `addonDirectory`.
They are never bundled or versioned; the default source-checkout folder is Git-ignored.
In the structured release, an empty setting uses `Morphbench/plugins` beside `app`.
Existing flat installations and source checkouts use `addons` beside the active configuration
file. An explicit nonempty path retains its meaning; relative paths use the process working
directory (normally `launcher` with the EXE). Installation still refuses
an existing ID with `alreadyInstalled`; replacement requires the separate **update** operation.
Incompatible or damaged packages cannot be enabled.

Application updates preserve installed add-ons and their registry files. They do not update
the add-on packages themselves; use the separate operation below. The SDK's tab-session data
keeps its browser-session lifetime and is not durable project storage.

To update, disable the package, upload the replacement ZIP with the manager's update control,
inspect the result, and explicitly enable it again. The target is the ZIP manifest's `id`;
an absent target returns `notFound`. Updating an enabled target returns `updateRequiresDisabled`,
including when its installed files are damaged. A successful update leaves the package disabled.
`version` is an opaque label: no semantic-version parsing or ordering is applied, so the same
label or an older-looking label can be installed. Validation or publication failures preserve
the previously selected package and activation state.

The same operations are available without opening a mesh. These source-checkout examples
use `python mb.py`; from a structured release's `Morphbench` directory, substitute
`python app/mb.py` (or `.\launcher\python\python.exe .\launcher\mb.py` with Launcher v3):

```text
python mb.py addons --json
python mb.py addons --load <full-path-to-plugin-folder-or-zip> --json
python mb.py addons --install <package-folder>/scene-inspector.zip --json
python mb.py addons --enable scene-inspector --json
python mb.py addons --disable scene-inspector --json
python mb.py addons --update <package-folder>/scene-inspector.zip --json
python mb.py addons --enable scene-inspector --json
```

`--load`, `--install`, `--update`, `--enable` and `--disable` are mutually exclusive; use separate commands.

For an existing local server:

| Request | Body | Result |
|---|---|---|
| `GET /api/addons` | — | `{apiVersion:1, addons:[...], directory, discoveryErrors}` |
| `GET /api/addons?rescan=1` | — | Discover new direct folders/ZIPs and return the same envelope |
| `POST /api/addons/load` | JSON `{path:"<absolute-folder-or-zip>"}` | Validate, snapshot and enable a new plugin |
| `POST /api/addons/install` | Raw ZIP bytes, `Content-Type: application/zip` | Installed package entry, initially disabled |
| `POST /api/addons/update` | Raw ZIP bytes, `Content-Type: application/zip` | Replacement package entry, still disabled |
| `POST /api/addons/enabled` | JSON `{id:"scene-inspector", enabled:true}` | `{apiVersion:1, addons:[...]}` after the change |
| `GET /addon-assets/<id>/<generation>/<relative-file>` | — | A validated asset of the currently selected, enabled generation |
| `GET /addons/<id>/<relative-file>` | — | Legacy route to the current enabled package asset |
| `GET /web/addon-sdk.js` | — | The host's v1 browser SDK |

Enable/disable requests require `Content-Type: application/json`. Browser administration
requests must come from the host page; cross-origin requests are rejected. Local automation
clients can omit `Origin`, as with the [HTTP API](http.md). HTTP errors use a failure status
and `{error:"message"}`; package errors also carry `code:"machineCode"`. Do not interpret a failed request as an empty list.

An ordinary package entry contains its manifest fields plus an opaque `generation` string,
`enabled` (boolean), `compatible`
(boolean), and `status` (`enabled` or `disabled`). Incompatible installed packages have
`status:"incompatible"`; invalid ones have `status:"invalid"`. Both carry an
`error:{code,message}` diagnostic. Treat `enabled` and `compatible` as separate conditions.
New installations and successful updates receive new generation identities, even when their
version labels match. Pass generation values through unchanged; do not parse or derive them.
The root viewer pins each frame's asset URL and every SDK request to its selected generation.

## Package format and limits

The ZIP must contain `addon.json` at its root, with the entry HTML and all other assets under
that same root. Do not ZIP the containing folder. The example manifest is:

```json
{
  "id": "scene-inspector",
  "name": "Scene inspector",
  "version": "1.0.0",
  "apiVersion": 1,
  "entry": "index.html",
  "description": "Neutral example of the Morphbench browser add-on API."
}
```

`id`, `name`, `version`, `apiVersion` and `entry` are required; `description` is optional.
Unknown manifest fields are rejected. IDs match `[a-z][a-z0-9-]{0,63}`. `name` and `version`
are nonempty strings; `apiVersion` is the integer `1`. The entry must name an included `.html`
file. Paths are relative, case-consistent, forward-slash paths. Absolute paths, `..`, backslashes,
links, encrypted ZIP members, duplicate/case-colliding paths and Windows-reserved names are rejected.
Allowed file extensions are `.html`, `.css`, `.js`, `.json`, `.svg`, `.png`, `.jpg` and `.jpeg`.

The `addonLimits` configuration object controls the following defaults:

| Key | Default | Meaning |
|---|---:|---|
| `maxArchiveBytes` | 16 MiB | Uploaded/compressed archive bytes |
| `maxFiles` | 256 | ZIP paths, including explicit and implicit directories |
| `maxFileBytes` | 4 MiB | Uncompressed bytes per file |
| `maxTotalBytes` | 16 MiB | Total uncompressed bytes |
| `maxCompressionRatio` | 200 | Maximum ratio per ZIP member |
| `maxManifestBytes` | 64 KiB | Manifest bytes |

The complete archive is validated before publication. Mutations take a nonblocking OS writer
lock; another CLI/server process gets `busy` instead of losing an enabled-state update. Package
files and enabled state remain separate from the mesh and skeleton inputs. Installation and
updating do not execute package code.

Registry format **v2** selects immutable generation directories with one atomically replaced
`state.json` pointer. Extracted files and the replacement state file are flushed with `fsync`
before publication/commit. Readers see a complete old or new package; injected failures and a
process crash before the state commit are tested. This does not establish durability through
every power-loss or filesystem failure. Previous generations and legacy package bytes remain
on disk; there is no automated garbage collection. A crash may leave an unselected generation.
The current host reads legacy v1 registries and writes v2 state on mutation. Older hosts reject
v2 state; retaining old package bytes does not make such a downgrade supported.

To pack the neutral example, run this from the source checkout's
`development/src/test/integration/fixtures/scene-inspector`, with an output folder
outside the repository:

```text
python -m zipfile -c <output-folder>/scene-inspector.zip addon.json index.html main.js style.css
```

Install that ZIP and then enable `scene-inspector`. The example can refresh a scene snapshot,
open a catalogued model, set an existing morph, reset morphs and select a view preset. Its labels
follow the host language. It has no external dependencies or off-machine requests.

## SDK and message protocol

Load the host SDK as a classic script before your own script:

```html
<script src="/web/addon-sdk.js" defer></script>
<script src="main.js" defer></script>
```

Use local external JS and CSS files; the host restricts scripts and assets to local package/SDK
resources and blocks network connections. There is no module import from Morphbench's core.
Specifically, CSP `connect-src 'none'` blocks **all** `fetch`/XHR connections, including a
relative request for JSON shipped inside the package. Put a mapping in a local classic JS
file, embed JSON in the HTML for your script to read, or let the user select a data file with
the browser File API. XML is not an allowed package asset extension.
The public global has three methods:

```javascript
const host = await MorphbenchAddon.connect(); // host.info result
const scene = await MorphbenchAddon.request("scene.get");
const unsubscribe = MorphbenchAddon.on("scene.changed", ({ method }) => {
  // Debounce a fresh read; do not write back in response to every notification.
});
unsubscribe();
```

`connect()` returns a promise for `host.info`, caching a successful connection for the frame's
lifetime. `request(method, params={})` returns a promise for the method's result.
`on(event, handler)` calls the handler with the event's `data` and returns an unsubscribe function.
Each request has its own **10-second timeout**. Completion, errors and timeouts remove the
pending request and its timer. Rejected `Error` objects have a machine-readable `.code`.
Opening the example directly, outside a Morphbench frame, fails with `notConnected`.

The transport is `window.parent.postMessage(message, "*")`. The wildcard is needed because
the sandbox frame has an opaque origin. The SDK accepts messages only from `window.parent`,
checks the API version and matches each response's unique string ID to a pending request.
The host independently verifies the sending frame and the enabled package.

```javascript
// Request
{ type: "morphbench-addon:request", apiVersion: 1, id: "unique-id",
  method: "scene.geometry", params: { shape: "Body" } }
// Successful response
{ type: "morphbench-addon:response", apiVersion: 1, id: "unique-id", result: {} }
// Failed response
{ type: "morphbench-addon:response", apiVersion: 1, id: "unique-id",
  error: { code: "unknownShape", message: "..." } }
// Notification
{ type: "morphbench-addon:event", apiVersion: 1,
  event: "scene.changed", data: { method: "..." } }
```

`scene.changed` announces an operation on the main host preview. Its `method` string identifies the operation
for diagnostics; it is not a replay recipe. Notifications have no request ID. Reads do not mutate
the scene. Debounce reads and keep them separate from mutations to avoid feedback loops.
`models.open` replaces the page and frame, so reconnect and read state after loading.
Independent previews use the scoped events described below and do not navigate the page.

## API v1

Only the parameters listed below are accepted. `params` must be an object, including for reads.
Unknown parameters, invalid numeric types, nonfinite numbers and invalid batches are rejected
before changing the preview. A zero morph value removes that name from the nonzero values map.

| Method | Parameters | Result |
|---|---|---|
| `host.info` | `{}` | `{apiVersion:1, addon:{id,name,version}, capabilities:[methodName,...], language:"en"\|"ru", scope:"browser-session", stateScope:"tab-session", stateLimits:{maxBytes,maxDepth}}` |
| `state.get` | `{}` | `{value:null\|JSON}`; `null` when no value was saved |
| `state.set` | `{value:JSON}` | `{value:JSON}`; validated detached copy of the saved value |
| `state.reset` | `{}` | `{value:null}` after deleting the add-on's saved value |
| `models.list` | `{}` | `{root:string\|null, entries:[catalogEntry,...]}`; includes models without TRI |
| `models.open` | `{name:catalogRelativeName}` | `{navigating:true}`, then the current viewer reloads |
| `models.selection.subscribe` | `{enabled:boolean}` | `{enabled:boolean}`; opt this frame into sidebar selection events |
| `morphs.get` | `{}` | `{names:[string,...], values:{name:nonzeroNumber,...}}` |
| `morphs.set` | `{values:{name:finiteNumber,...}}` | The same shape as `morphs.get` after merging the complete batch |
| `morphs.reset` | `{}` | The same shape as `morphs.get`, with `values:{}` |
| `scene.get` | `{}` | Scene snapshot described below |
| `scene.geometry` | `{shape:existingShapeName}` | Geometry snapshot described below |
| `view.get` | `{}` | `{state:viewState, presets:{presetName:[yaw,pitch],...}}` |
| `view.set` | Optional `{preset,yaw,pitch,zoom,pan,visibleShapes}` | The same shape as `view.get` after applying validated changes |

`capabilities` lists the methods supported by the connected host, including `state.get`,
`state.set` and `state.reset` in this extension. Check capabilities before using an additive
method against an older v1 host. Catalogue entries have
`name`, `nif`, `tri` (nullable), `kind` (nullable), `folder`, `file` and `index`. Pass the exact
`name` from `models.list` to `models.open`; arbitrary filesystem paths are not accepted.
The response is emitted before navigation. Model selection retains the active add-on and uses
the full catalogue (`all=1`). It resets unsaved morph, view and workspace preview changes exactly
like normal model selection. Save work through the host's usual controls before switching models.

### Sidebar model selection

An independent-preview plugin can opt into the host's left model browser without reloading
its frame. Check the additive `models.selection.subscribe` capability first, register a
`models.selected` handler, then enable the subscription:

```javascript
const host = await MorphbenchAddon.connect();
if (host.capabilities.includes("models.selection.subscribe")) {
  MorphbenchAddon.on("models.selected", ({ root, name }) => {
    // Update your resource selection. The plugin decides the resource's role
    // and whether to replace a preview; the host does not infer body families.
  });
  await MorphbenchAddon.request("models.selection.subscribe", { enabled: true });
}
```

While subscribed, selecting an exact catalogue entry in the sidebar emits
`models.selected` with `{root,name}` to the current plugin instead of navigating. The
host keeps the plugin frame, independent previews, unsaved controls and main scene intact;
it does not change the main scene's name in the URL or apply morphs. The plugin owns
validation of its resource family, replacement previews and user-facing status.

The subscription belongs only to the enabled current frame, package generation and
catalogue root. Frame reload, closing or switching plugins clears it; reopening requires
another explicit subscription. Invalid catalogue names are ignored. A changed root or
stale frame cannot receive selections under an old subscription. Registry refreshes and
normal SDK authorization detect external disable/replacement as described below; the
subscription does not add background polling or promise instant external invalidation.

Request `{enabled:false}` to restore ordinary sidebar navigation. Plugins that never
subscribe, older hosts and the core workspaces retain their existing model selection.
Explicit SDK `models.open` always keeps its documented navigation behavior, even while
subscribed. Folder, skeleton and catalogue-filter reloads are separate host operations.

Application 0.10.0 adds three SDK shortcuts for the main scene. They use the
same promises, checks and v1 messages as `request`. Check for
`MorphbenchAddon.morphs` if the plugin also supports older hosts.

```js
await MorphbenchAddon.connect();
const { morphs } = MorphbenchAddon;
const state = morphs ? await morphs.get() : await MorphbenchAddon.request("morphs.get");
if (state.names.includes("Waist")) {
  const values = { Waist: 0.5 };
  if (morphs) await morphs.set(values);
  else await MorphbenchAddon.request("morphs.set", { values });
}
```

`await morphs.reset()` is equivalent to `await MorphbenchAddon.request("morphs.reset")`.
It clears all main scene values. Use `previews.morphs.*` for independent previews.

The main `morphs.set` accepts names already in `names` and preserves other slider values.
New fields require the optional `previews.fields.apply` on an owned preview.
If any name or value is invalid, none of that batch applies.
With no loaded morphs, `morphs.get` returns empty names and values.

`view.set` accepts an existing preset name; finite `yaw` and `pitch` in degrees; positive finite
`zoom`; `pan:[x,y]` containing two finite float32-representable numbers; and `visibleShapes:[name,...]` containing existing
shape names. `visibleShapes` replaces the viewer's selected shapes, and `[]` hides all of them.
Native file-visibility policy remains a separate state. A preset applies first, then supplied
angles override its angles; an omitted angle keeps the current/preset angle. Existing camera
normalization and limits apply, so read the returned state. The entire request is validated first.

The `state` returned by `view.get` contains precise numeric camera values: `yaw`, `pitch`, `preset` (nullable), `zoom`,
`pan`, `colouring`, `highlightMorph`, `visible` (null means all selected),
`respectFileVisibility`, `showFileHidden`, `colliders`, `bumper`, `width`, `height`, `light`
and nullable `focus`. `light` contains `follow`, `direction`, `cameraDirection`, `worldDirection`,
`ambient`, `diffuse` and `fill`; a focus contains `name`, `centre` and `radius`. Numeric view data
is not rounded for display. V1 only allows the view setters listed above.

`scene.get` returns:

```javascript
{
  open: true,
  names: { nif: "body.nif", tri: "body.tri", skeleton: "skeleton.nif", ragdoll: null },
  summary: { /* normal Morphbench summary */ },
  shapes: [{ name: "Body", vertices: 100, triangles: 160, visible: true }],
  workspace: { mode: "morphs", tab: "sliders", tabs: [/* available tabs */] },
  colliders: { /* capsule editor snapshot */ },
  fileVisibility: { /* native evidence plus separate viewer/policy inclusion */ }
}
```

File names are nullable basenames; the summary can include source paths. `summary` contains
`nif`, `tri`, `triKind`, `shapes`, `vertices`, `bones`, `morphs`, `skeleton`, `colliders`, `ragdoll`
and `bounds:{min,max}`. It describes the opened sources, not a game observation. A shape's
`visible` reports inclusion under current viewer and native-file visibility policy. With no
mesh, `open:false`, `summary:null` and `shapes:[]` remain valid.

`workspace` describes the current mode/tab. `colliders` is the capsule editor payload, including
availability, body-local geometry, selected capsule, supported/editable flags, edits/original
capsules and distinct `bodyMatrices`/`nodeMatrices` when available. It is a read snapshot;
v1 has no capsule-writing method. See [workspace.md](workspace.md) for frame semantics and
[visibility.md](visibility.md) for the native evidence in `fileVisibility`. These snapshots
do not resolve game overrides or simulate physics.

`scene.geometry` returns:

```javascript
{
  name: "Body", space: "model",
  vertices: [/* x0,y0,z0,x1,y1,z1,... after current morphs */],
  baseVertices: [/* x0,y0,z0,... at rest */],
  triangles: [/* i0,i1,i2,... zero-based vertex indices */],
  boneNames: [/* bone names used by this shape */]
}
```

Arrays are detached copies. Changing them changes only the add-on's copy. Positions are in
model space, in game units; they do not include the view camera transform. Capsules have a
different, explicitly body-local frame; do not compare their endpoints directly with model-space
vertices. Use the appropriate snapshot matrices when converting frames. Geometry uses the
Float32 morph deltas read by Morphbench. It describes the model before runtime skinning.

For a file-backed shape, `nifSha256` and `shapeBlock` identify the geometry in the open file.
Rigid shapes include `shapeToModel`, a row-major matrix acting on column vectors, and
`rootPolicy: "include-authored-root"`. Both returned arrays already include that transform.
An ambiguous name or unresolved rigid path returns `unavailableFrame`. Skinned shapes retain
the pre-skin convention. The digest describes the loaded bytes. Verify the game asset separately.

Host error codes include `invalidParams`, `unknownMethod`, `serverRequired`, `noMesh`,
`unknownShape`, `incompatibleApi` and `staleGeneration`. Session-data errors are described below.
Registry/disabled-package failures can supply additional
codes. SDK transport failures include `timeout`, `notConnected`, `disconnected` and
`invalidResponse`. Display error messages with `textContent`, not HTML interpolation.

## Independent previews

This additive API lets an add-on place several host-rendered models side by side. Each opaque
`preview` handle owns **one independent model and its camera**. It is not an interface for
several cameras sharing one model. The host owns the canvases, rendering and mouse gestures;
the sandboxed add-on receives no DOM, renderer or live geometry-buffer access. The main viewer's
model, morphs and view remain unchanged when an independent preview is loaded or edited.

Use `host.info.capabilities` to detect the individual methods. Supporting hosts also return
`previewLimits:{maxPreviews,loadTimeoutMs}` from `host.info`; defaults are **4** previews and
**8000 ms**. Pending loads reserve preview capacity too. `previews.list` reports successfully
published previews, not pending loads. Limits are per active add-on frame.

| Method | Parameters | Result |
|---|---|---|
| `previews.create` | `{name:catalogRelativeName,before?:previewHandle}` | `{preview:string,name:string}` |
| `previews.list` | `{}` | `{previews:[{preview:string,name:string},...]}` |
| `previews.close` | `{preview}` | `{closed:true}` |
| `previews.scene.get` | `{preview}` | The `scene.get` schema for this preview |
| `previews.geometry` | `{preview,shape:existingShapeName}` | The `scene.geometry` schema for this preview |
| `previews.morphs.get` | `{preview}` | The `morphs.get` schema for this preview |
| `previews.morphs.set` | `{preview,values:{name:finiteNumber,...}}` | The `morphs.get` schema after merging this preview's complete batch |
| `previews.morphs.batch` | `{inputRevision,updates:[{preview,values},{preview,values}]}` | `{revision,updates:[{preview,names,values},...]}` in request order |
| `previews.morphs.reset` | `{preview}` | The `morphs.get` schema with `values:{}` for this preview |
| `previews.view.get` | `{preview}` | The `view.get` schema for this preview |
| `previews.view.set` | `{preview,preset?,yaw?,pitch?,zoom?,pan?,visibleShapes?}` | The `view.get` schema after validated changes |
| `previews.link` | `{previews:[preview,...],properties:["orientation"]}` | The same link object |
| `previews.unlink` | `{}` | `{previews:[],properties:[]}` |

Check for `previews.morphs.batch` in `host.info.capabilities` before using it. Submit two
distinct live handles with **complete** morph maps. An empty map resets that preview.
Use a positive safe integer greater than both previews' previous batch revisions.
On success, both models have the same revision as the input and redraw together on the
next browser frame. Each `previews.changed` event carries that revision. Invalid geometry,
a closed handle or `staleRevision` leaves the prior pair intact. Older hosts support the
individual merge and reset methods.

`previews.create` accepts the exact `name` from `models.list`, not an arbitrary filesystem path.
The optional `before` parameter is available only when `host.info.capabilities` includes
the feature flag **`previews.create.before`**. It is not a separate RPC method. Pass a live
preview handle owned by this frame to insert the new surface immediately before that
surface. This lets a plugin stage a replacement in the same screen position, validate it,
and then close its old preview without swapping the other panel. Creation itself never
closes or edits the anchor or counterpart. Without `before`, the new surface is appended
as before; omit the parameter on hosts without the flag.

The anchor is checked before loading and again before publication. An unknown, closed or
foreign handle fails with `unknownPreview`; malformed values fail with `invalidParams`.
Usual frame/generation authorization still applies. If the anchor closes while loading,
the candidate is discarded and existing previews remain unchanged apart from the explicit
anchor closure. Staging still consumes normal preview capacity; a full host returns
`previewLimit`, without closing a model to make room.

This first preview surface requires a model with renderable mesh triangles. A body NIF without
TRI is supported; a mesh-less skeleton or node-only NIF is refused with `noMesh` before GPU
allocation. Use **Physics → Havok** for skeleton-only inspection.
The method loads a fresh model without navigating or resetting the add-on. The host uses
`GET /api/preview-payload?name=<catalogRelativeName>&all=1` to obtain an independent payload through
the existing facade and source/root checks. This endpoint leaves the server's main facade
unchanged; it is distinct from the state-changing `/api/payload` route. The add-on calls
`previews.create` through the SDK, since its CSP still prohibits direct `fetch` requests.
HTTP automation can also select by `index` instead of `name`, with optional `root` and
`all=1` under the normal source checks. The SDK selects the model only by `name` and uses the host's
current server root; it cannot select another root. The HTTP route does not itself create
an SDK handle or a persistent server session.

Loading and re-authorizing the requesting frame must finish within the host's load budget,
shorter than the SDK's 10-second request deadline. Failure, cancellation or timeout publishes
no surface. A late result cannot revive a preview after the frame has gone away. Closing a
preview frees its resources; its handle must no longer be used. Handles are not persistent
IDs: save catalogue names and your own input data if you need to recreate previews later.

Preview failures include `unknownPreview` for an invalid or expired handle, `previewLimit`
when capacity is exhausted and `previewTimeout` when the host's load budget expires.
`maxPreviews` and `loadTimeoutMs` must be positive safe integers, with `loadTimeoutMs < 10000`;
invalid limit configuration rejects preview calls with `invalidParams`. Ordinary
`invalidParams`, `unknownShape`, `noMesh`, `disabled` and `staleGeneration` checks still apply.

All morph names and shape names are checked against the **explicit target preview**. The
existing finite-number validation, complete-batch rejection and view normalization still
apply. A morph batch for one preview cannot alter another preview or the main model. Separate
requests to two previews are separate operations, not a cross-model transaction. Two models
having the same morph name does not establish a correspondence between them. An add-on such
as CLAW owns its mapping and calculations and must supply each target's intended names and
values; never send mapped values to an unscoped `morphs.set` expecting them to reach another model.
Legacy `models.open`, `morphs.*`, `scene.*` and `view.*` keep their original behavior and strict
parameter schemas; they do not accept a `preview` parameter.

A frame has one linked group with at least two distinct handles. The default group uses
`properties:["orientation"]` and synchronizes yaw and pitch from its first member.
Zoom, pan, focus and framing then remain independent. The full camera option below
adds zoom and pan. Use `previews.unlink` to remove the group.

`previews.changed` announces creation, closure and morph operations. Camera changes have their
own event. The new notifications have these data objects:

```javascript
// A scoped preview operation; reads do not emit changes.
{ preview: "opaque-handle", method: "..." } // previews.changed
// A changed view, with the same unrounded state returned by previews.view.get.
{ preview: "opaque-handle", state: viewState, revision: 1,
  source: "initiating-preview-handle", method: "..." } // previews.view.changed
```

`revision` increases monotonically for camera changes in each preview. `source` is the original initiating
preview handle, including notifications for linked peers; it is not an add-on ID or a DOM
window. Redundant changes are suppressed. Subscribe with `MorphbenchAddon.on` and use the
snapshot to refresh your controls, rather than writing it back and creating a feedback loop.
Shape-visibility and viewport-size changes do not promise camera notifications.

A generic two-model setup, using two names explicitly selected from `models.list`:

```javascript
async function openPair(leftName, rightName) {
  const host = await MorphbenchAddon.connect();
  const required = ["previews.create", "previews.close", "previews.link",
    "previews.morphs.get", "previews.morphs.set", "previews.view.get"];
  if (!required.every(name => host.capabilities.includes(name))) {
    throw new Error("This host does not support independent previews.");
  }
  const created = [];
  try {
    created.push(await MorphbenchAddon.request("previews.create", {name:leftName}));
    created.push(await MorphbenchAddon.request("previews.create", {name:rightName}));
    await MorphbenchAddon.request("previews.link", {
      previews:created.map(item => item.preview), properties:["orientation"]
    });
    return {left:created[0].preview, right:created[1].preview};
  } catch (error) {
    await Promise.allSettled(created.map(({preview}) =>
      MorphbenchAddon.request("previews.close", {preview})));
    throw error;
  }
}

async function applyPair(pair, leftValues, rightValues) {
  await MorphbenchAddon.request("previews.morphs.set", {
    preview:pair.left, values:leftValues
  });
  await MorphbenchAddon.request("previews.morphs.set", {
    preview:pair.right, values:rightValues
  });
}
```

The frame owns its preview handles, pending loads, link group and rendering resources. Frame
recreation, selecting another add-on or closing the inspector disposes them. An update or
external disable invalidates them when the normal registry/generation checks detect it;
instant shutdown of another open viewer is not promised. Session-data storage remains the
separate contract below and does not preserve preview handles or automatically restore edits.

These operations do not write source files, configuration or installed add-on packages, and
require no new native Runtime or Launcher binaries. They show file-based offline previews.
Game physics, contacts and runtime skinning require observation in the game.

## Consistent reads, camera and guides in 0.11

Check `(await MorphbenchAddon.connect()).capabilities`. All methods below use the v1
transport. The frozen `scene`, `preview` and `previews` shortcuts take the same object as
`request(method, params)`. Keep the existing single-shape calls as a fallback for RC2.

```js
const sdk = MorphbenchAddon;
const host = await sdk.connect();
if (host.capabilities.includes("scene.skeleton")) {
  const {revision, shapes} = await sdk.scene.get();
  const rig = await sdk.scene.skeleton({revision, space: "scene"});
  const pelvis = rig.nodeMatrices["NPC Pelvis [Pelv]"];
  if (shapes.length) await sdk.scene.geometry({revision, shape: shapes[0].name});
  if (pelvis && host.capabilities.includes("preview.set")) {
    const center = pelvis.slice(0, 3).map(row => row[3]);
    await sdk.preview.set({revision, items: [{kind: "sphere", center, radius: 8, index: 0}]});
  }
}
```

`scene.get` and `scene.changed` supply the main scene revision (`scene.revision`).
An optional matching `revision` protects `scene.geometry` and `scene.skeleton`.
On `staleRevision` discard the group and read the scene again. `noSkeleton` means
no skeleton snapshot is available. `sourceSha256` identifies the NIF. Read the original
4 × 4 affine `nodeMatrices` by case-sensitive name, in game units, acting on column
vectors. These are scene transforms before skinning, independent of Havok body frames.
`nodes` lists block, name and parentBlock in this snapshot. `parents` maps unique
names to parent names. Check `issues`, `ambiguousNames`, `unresolved` and `reflectedNames`
before attaching an object. An unnamed, ambiguous or unusable node has no matrix.
A reflection is preserved and marked. No source paths are included in this response.

`preview.set` replaces the active plugin's entire display layer. Pass up to `host.guideLimit`
spheres with finite XYZ centers, positive radii and distinct nonnegative integer indices
(default to the array position). `preview.clear()` and closing the plugin remove the layer.
These screen guides follow the orthographic camera and never edit physics or test occlusion.

```js
// a and b are handles returned by previews.create. Use a fresh, increasing inputRevision.
const {previews} = sdk;
const inputRevision = 42;
if (host.capabilities.includes("previews.snapshot")) {
  await previews.morphs.batch({inputRevision, updates: [
    {preview: a, values: {}}, {preview: b, values: {}}
  ]});
  const pair = await previews.snapshot({previews: [a,b], inputRevision,
    include: ["view","morphs","geometry"], includeBase: true});
  if (host.capabilities.includes("previews.capture")) {
    const frames = await previews.capture({previews: [a,b], revision: pair.revision,
      inputRevision, width: 640, height: 480});
    // Each frames.previews[i].png is an ArrayBuffer of PNG bytes.
  }
}
```

- `previews.snapshot` reads distinct handles together in request order. Defaults are
  `["view","morphs","shapes"]`. Request `["view"]` alone to avoid geometry and morph lists.
  The result contains `revision`, `inputRevision` and `previews`. Each row has `preview`,
  `name`, both revisions and the requested fields. `view` includes `visibleShapes`,
  `morphs` holds names and current values. `shapes` gives name, block, visibility and vertex count.
- `geometry` adds flat model-space xyz `vertices` and, by default, `baseVertices` for
  every shape including hidden ones. For sparse reads pass `items` such as
  `[{preview:a,shape:"body",indices:[7,2]},{preview:b,shape:"fur",indices:[1]}]`.
  Supply at least one item per handle and at most one per shape per handle.
  Omit indices for the full shape. Both arrays follow the exact order of the returned
  zero-based `indices`, including repeats. `vertexCount` still counts the whole shape.
  An invalid index or an ambiguous frame rejects the entire request.
- `nifSha256`, `triSha256` and `shapeBlock` identify the data when available.
  `precision:"float32"` describes source positions and applied offsets. `quantization`
  describes active offsets as `none`, `int16-exact`, `float32` or `mixed-exact`.
  Rigid shapes include their authored transform, applied with JS number arithmetic.
  Skinned vertices are sampled before skinning and solver motion.
- `inputRevision` checks a shared successful morph batch. A separate edit invalidates
  that pairing. The optional snapshot `revision` also guards later camera and selection
  changes. Revisions are scoped to this plugin session. `host.snapshotLimits` bounds total
  shapes, vertices and capture pixels. Split large selections into pages bound to the same
  revision. Check `host.exportLimits.maxBytes` separately before preparing a download.
- `previews.link.camera` permits `properties:["orientation","zoom","pan"]` on
  `previews.link`. The reply adds `views` with each actual `{preview,view}`. Focus and
  model bounds remain local. `previews.capture` requires the snapshot `revision`, draws
  only these preview canvases and checks the revision and plugin again after encoding.
  Omit both dimensions for native pixels or set both to integers 1–8192 for proportional
  fitting with transparent padding. A concurrent capture returns `captureBusy`. A missing
  render surface or context yields `captureUnavailable`. The host writes no image files.

## Editing a preview field

Check `host.info.capabilities` for each `previews.fields.*` method. SDK v1
uses the **snapshot** revision for every call. The example assumes an open
preview and the actual shape and slider names from that model.

```js
const {previews} = MorphbenchAddon;
const {revision} = await previews.snapshot({previews: [preview], include: ["morphs"]});
const key = {preview, shape, morph, revision};
const {indices, deltas} = await previews.fields.get(key);
for (let i = 0; i < deltas.length; i++) deltas[i] *= 0.75;
const saved = await previews.fields.apply({...key, indices, deltas});
const {recipe} = await previews.fields.recipe({preview, revision: saved.revision});
await previews.fields.reset({preview, revision: saved.revision});
```

- `get` accepts `source: "base"` or `"effective"` (default), even at a zero
  coefficient. It returns copies of sorted indices and flat XYZ triples per +1,
  decoded to float32 in unposed **shape** coordinates. Only exact zero vectors are
  omitted. Geometry snapshots remain in model space. The response includes
  `vertexCount`, `shapeBlock`, `topology`, `nifSha256` and `triSha256`.
- Check `host.info.capabilities` for `previews.fields.getMany` before requesting several
  fields together. Pass one `preview`, its `revision`, an optional `source` and an ordered
  `fields` array of distinct `{shape, morph}` pairs. The response has one `preview` and
  `revision` and a `fields` array of the same length and order, with the same data as
  `get` for each pair. A stale revision, an invalid item or a request beyond
  `host.info.fieldLimits` rejects the entire read. The vertex budget counts the stored
  rows across all requested fields. The read preserves the current input revision.
  On older hosts issue separate `get` calls with the same revision.
- `apply` replaces one complete field. Omitted vertices become zero. For an atomic
  edit of several parts send `{preview,revision,updates:[{shape,morph,indices,deltas}, ...]}`.
  Require ascending unique indices and exactly three finite components per row.
  Set `create:true` only for a field absent on this shape. New channels start at
  zero. The same channel on multiple shapes shares one coefficient. See
  `host.info.fieldLimits` for the maximum fields and total vertices per overlay.
- On success `apply` and `reset` return the new snapshot revision and invalidate
  the pair's prior `inputRevision`. Reapply `previews.morphs.batch` with a higher
  input revision. Handle `staleRevision` by re-reading the pair. Missing or
  ambiguous source data gives `unavailableFieldSource`. Do not reuse indices.
- `reset` restores one edited shape/morph pair, or the whole preview if both
  names are omitted. `morphs.reset` only zeroes coefficients. Closing the
  preview discards temporary fields. `recipe` returns a portable record of
  replacements on this built NIF/TRI. It contains no source paths and cannot
  be applied to a BodySlide project before Zap.

## Add-on session data

The host page stores one JSON value per add-on ID in its own `sessionStorage`; the opaque
frame receives no storage handle. The host derives the namespace from the validated sending
frame and installed ID. Parameters cannot select another add-on's namespace; extra keys such
as `id` are rejected. With no prior value, `state.get` returns `{value:null}`.

```javascript
const host = await MorphbenchAddon.connect();
if (["state.get", "state.set", "state.reset"].every(name => host.capabilities.includes(name))) {
  const { value } = await MorphbenchAddon.request("state.get");
  // Restore your own controls explicitly; applying morphs needs a separate deliberate request.
  await MorphbenchAddon.request("state.set", { value: { selectedFamily: "example" } });
  await MorphbenchAddon.request("state.reset");
}
```

Values are detached finite, acyclic JSON: null, booleans, strings, finite numbers, arrays and
plain objects with string keys. Dates, Maps, native objects, `undefined`, nonfinite numbers and
cycles are rejected with `invalidState`; corrupt stored JSON also returns `invalidState`.
`addonStateMaxBytes` defaults to **65536** UTF-8 bytes of the JSON serialized by the browser, and
`addonStateMaxDepth` defaults to **32**; `host.info.stateLimits` exposes them as `maxBytes` and
`maxDepth`. The root value has depth 0 and each nested value increases it by one. Oversized or
overdeep values return `limitExceeded`. Unavailable storage or a browser quota failure returns
`stateUnavailable`. A rejected write preserves the previous value. Get/set results are copies.

Saved data survives `models.open`, reload and frame recreation in the same browser tab/origin,
and a package update that retains the same ID. Saving, reading or resetting it does not apply
or replay preview changes, emit `scene.changed`, or reset morphs. The add-on decides when to
restore its controls and whether to request any deliberate scene changes.

The guarantee ends when the tab closes, the origin changes or browser storage is cleared;
an origin includes the port, and the server does not promise port stability. A browser may
restore a previous tab session, but this is not durable project storage. Export important work
through an explicit file workflow.

## Prepared file exports

This API v1 extension lets an add-on offer a JSON or XML preset or a ZIP archive for download.
Check `host.info.capabilities` for the relevant method. The sandbox stays
`sandbox="allow-scripts"`: it is not granted `allow-downloads`, filesystem access or arbitrary
URL navigation. An SDK request never starts a download on its own.

| Method | Parameters | Result |
|---|---|---|
| `exports.prepare` | `{filename:string,format:"json"\|"xml",text:string}` | `{prepared:true,filename,format,bytes}` |
| `exports.prepareZip` | `{filename:string,entries:[{path:string,data:ArrayBuffer}]}` | `{prepared:true,filename,format:"zip",bytes}` |
| `exports.cancel` | `{}` | `{cancelled:boolean}` |

```javascript
const host = await MorphbenchAddon.connect();
if (!host.capabilities.includes("exports.prepare")) {
  throw new Error("This Morphbench host does not support file exports.");
}
MorphbenchAddon.on("exports.requested", ({filename, format, bytes}) => {
  // The browser was asked to download this snapshot; a completed disk save is not observable.
});
await MorphbenchAddon.request("exports.prepare", {
  filename: "edited-preset.v2.json",
  format: "json",
  text: JSON.stringify(editedPreset, null, 2) + "\n"
});
// The host now presents its own Download and Discard buttons outside the iframe.
// A person clicks Download to request the browser's ordinary file download.
```

For ZIP export, check for `exports.prepareZip` and pass a portable `.zip` filename and an ordered
list of files. Supply a fixed `ArrayBuffer` for each file, such as `new TextEncoder().encode(json).buffer`.
The host writes a stored ZIP with UTF-8 names and copies the file bytes unchanged. Use `/` between
portable path components. Absolute paths, traversal, device names, ambiguous case or Unicode aliases,
and file/directory collisions are rejected. Each component allows up to 255 UTF-8 bytes. ZIPs accept
1 to 1024 files and paths up to 1024 UTF-8 bytes, with payload and archive headers sharing the byte budget.

The host keeps one immutable pending snapshot per active frame. Preparing another valid
file replaces the previous one; a rejected preparation preserves it. Later edits in the
add-on do not alter the prepared bytes: prepare again to export those changes. Cancel removes
the pending control without changing the model, session data or installed add-on. Returning
to the inspector, changing add-ons or closing the frame clears pending exports.

`host.info.exportLimits` returns `{maxBytes,authorizeTimeoutMs,pendingTtlMs,urlTtlMs,
maxSupportedBytes:33554432,formats:["json","xml","zip"],maxFilenameBytes:255,maxZipEntries:1024,maxZipPathBytes:1024,
pendingFiles:1,retainedUrls:1}`.
`addonExportMaxBytes` defaults to **1048576** bytes; this is a default, not a fixed SDK
transport limit. For a large geometry export, explicitly configure the host before startup:

```json
{
  "addonExportMaxBytes": 33554432,
  "addonExportPendingTtlMs": 300000,
  "addonExportUrlTtlMs": 60000
}
```

The hard supported maximum is **32 MiB**. Values above it fail with `invalidExportConfig`;
an export above the configured byte limit fails with `limitExceeded` and preserves the previous
snapshot. Pending snapshots expire after **300000 ms** by default, including during authorization;
retained object URLs expire after **60000 ms**. Both TTL settings must be positive safe integers
at most **3600000 ms**. The host emits `exports.expired` with `{filename,format,bytes,
reason:"pendingExpired"}` and displays an expiry message; prepare again to obtain a new snapshot.
Timers are also guarded by deadline checks when the browser throttles callbacks.
Restart the server and reload the viewer after changing host settings or installing this
extension. Reloading static JavaScript while an older backend still serves its old settings
payload does not upgrade that backend. Earlier hosts without these TTL fields have only their
older resource-lifetime contract; check the connected host's reported limits.

`addonExportAuthorizeTimeoutMs` defaults to **8000 ms** and must be below the SDK's 10-second
request deadline. Limits must be positive safe integers. Text is valid Unicode and is exported
byte-for-byte as UTF-8, with no newline, numeric or whitespace normalization. JSON must parse;
XML must be well formed and cannot contain DTD/entity declarations or XML stylesheets. The
host never executes or inserts the contents as markup. A filename is one portable leaf with
the exact lowercase `.json` or `.xml` suffix matching `format`; letters, marks, numbers, spaces,
dots, `_` and `-` are allowed in its base. Paths, leading dots, repeated dots, trailing spaces,
control/bidi characters and Windows device names are rejected. The filename byte limit is
separate from the content limit.

Download requires a real click on the host-owned button. Before creating a Blob, the host
rechecks the sending frame, enabled/compatible installed package, generation and exact pending
snapshot, including after asynchronous registry authorization. A timeout, cancellation,
replacement or late authorization cannot trigger a download for an old snapshot. The Blob uses `application/zip` for ZIP and `text/plain;charset=utf-8` for text. The browser
uses the supplied filename and handles the download destination and prompts. The host retains at most one object URL and revokes
it on the next download, its TTL, or frame teardown. The host bounds retained resources to one
pending file and one object URL, each within the configured byte limit. This is not a peak-heap
guarantee: the producer, `postMessage` copy, UTF-8 encoder, JSON/XML parser and Blob can coexist.
Validation is synchronous; checks before and after validation/allocation prevent publishing or
downloading after a deadline, but cannot preempt a parser already running. Large export text
need not be rendered into a textarea or the document to be downloaded.

`exports.requested` carries `{filename,format,bytes}` after a browser download request. It is
not a disk-save acknowledgement. Validation failures use `invalidParams`, oversized content
uses `limitExceeded`, and invalid settings use `invalidExportConfig`. Authorization uses the
usual `disabled`/`staleGeneration` codes. Download-time timeout or unavailable browser support
is shown on the host control (`exportTimeout`/`exportUnavailable`); the pending file can be
retried deliberately. Add-ons receive no arbitrary output path, server write or native call.

For optional local calculation modules embedded in add-on JavaScript, see
[WebAssembly inside an add-on](addon-wasm.md). This is a separate browser capability, with no
new Morphbench RPC or additional iframe privileges.

## Isolation and lifecycle

The inspector runs in an iframe with `sandbox="allow-scripts"`, without `allow-same-origin`.
It cannot access the host's DOM or import its internal objects. The supported public interface
is the SDK and versioned protocol above; internal viewer classes, DOM structure and render
buffers are not an add-on API. No credentials, arbitrary filesystem access or server execution
are supplied through v1.

This is trust isolation, **not a malware sandbox**. An enabled package executes JavaScript and
can request the permitted preview mutations and read exposed source metadata/geometry. Install
packages whose source you trust. The CSP blocks external network access and iframe navigation
features are restricted, but no promise is made to contain browser vulnerabilities, resource
exhaustion or malicious computation.

Disable unloads the active frame in the viewer where the action occurs. Every later SDK request
is checked against the registry's current enabled/compatible state and frame generation.
After replacement and re-enabling, an old frame cannot act as the new package: its next SDK
request receives `staleGeneration` and the host closes it. Deferred navigation also rechecks
the generation. Old generation asset URLs fail with `staleGeneration`; the legacy asset route
addresses the current package and does not pin its identity. Reload viewers left open across
an update so they load the current root host and package frame. Disabling does not rewind
completed edits or guarantee that JavaScript already running in another open viewer instantly
stops; close/reload those viewers to end their frames. Frame recreation resets the add-on's own
in-memory state; the explicitly saved session data above remains within its stated lifetime.
Browser preview changes do not automatically become server, disk or game state.
No result from an add-on establishes runtime contact, physics, culling or visual quality in Skyrim.
