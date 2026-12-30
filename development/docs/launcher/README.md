# Optional Launcher v3 compatibility

Русская версия — [README.ru.md](README.ru.md).

Start the application directly with `python app/mb.py` using the installed interpreter.
Register that interpreter in MO2 to use its virtual filesystem. Launcher v3 provides
an alternate entry point with its own fixed Python. Application code owns the
window, options, discovery, diagnostics, HTTP and server lifetime.

| File | Responsibility |
|---|---|
| `morphbench.cs` | fixed interpreter/shim invocation and pure Windows argv quoting |
| `mb.py` | Application-owned shim, discovery and compatibility adapters |
| `morphbench.manifest` | compiled Windows manifest |
| `development/tools/release-build/build.cmd`, `development/tools/release-build/make-icon.py` | source-only recipes; generated output in `target/launcher/` |

Installation stays `root/Morphbench/{launcher,app,plugins}`. Optional Root Builder
supports MO2 deployment; manual installation extracts Morphbench from inside root.
See [installation](../application/docs/install-layout.md).

## Fixed native boundary

Only `python/python.exe` and `mb.py` beside the EXE are native anchors. The host opens
them through the filesystem, uses no shell/console/redirected pipes and passes all
original arguments, cwd and environment to the shim. C# interprets no App option,
setting, PATH, registry, JSON or HTTP protocol.

`morphbench/gui/launcher.py` owns pure policy functions and LauncherSession, which reuses
WebServer/ServerLink. `morphbench/gui/launcher_window.py` owns stdlib Win32 controls and
a serialized worker/parent watch. Closing stops only the session's in-process server.
See [protocol and migration](../application/docs/launcher-protocol.md).

Keep the v1–v3 releases intact. The release builder checks the original v3 archive
against `runtime-lock.json` before including it as a separate download.

## Build and source development

Run `development/tools/release-build/build.cmd` from the checkout. It compiles host/icon only into
ignored `target/launcher/`, without downloading or selecting Python. To run this EXE
against source, stage the pinned Runtime's python/ and vendor/ beside it, copy
development/src/main/launcher/mb.py beside it, and set MORPHBENCH_APP to absolute `<checkout>/development/src/main/application`.
A bare EXE without its bundled interpreter is deliberately not runnable. Never modify
an installed/published Runtime for source development.

See the [build guide](../application/docs/building.md).
