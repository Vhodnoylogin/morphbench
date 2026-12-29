# MorphBench modules

[Русский](README.ru.md)

The CLI and the browser share the public Python `MorphBench` facade. `api.py`
owns the open model and assembles operations provided by the domain modules.
`workspace.py` validates recipes and commits staged edits only after validation.
Plugins use the public SDK and get detached views of the scene.

| Directory | Responsibility |
|---|---|
| `common/` | NIF model, frames and numbers, visibility, bounds, catalogue, environment, logging and translations |
| `morphs/` | TRI, sliders, field editing, source projects, recipes, comparisons and bounding-sphere export |
| `physics/` | Compose the three overlays, preserve documents and coordinate the editor |
| `physics/common/` | Bone chains, data types and transforms shared by physics tools |
| `physics/havok/` | Bodies, capsules, fitting, HKX frames, NIF and PPB edits |
| `physics/cbpc/` | TXT parsing, weight interpolation, spheres and capsules |
| `physics/fsmp/` | XML parsing, joint parameters, frames and limits |
| `plugins/` | Package registry, tab API, state and preview isolation |
| `gui/` | Launcher window, local server, camera, WebGL, PNG and page assembly |
| `slots/` | Retained placement methods and Body Slots adapter |

`config.py` keeps per-instance fallback defaults. `SessionEdit` shares configuration
and the input model, isolates editable data and invalidates staged state on commit.
NIF edits go to separate files and preserve user inputs.

`common/environment.py` loads `mb_paths` from the application in a flat installation.
Qualified imports require the helper belonging to that same parent package.
Older paths including `morphbench.model` and `presenters.smp` share the same module
objects. See [contracts](../../../../docs/design.md) and [page assembly](../web/README.md).
