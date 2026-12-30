# Installing and updating morphbench

Русская версия — [updating.ru.md](updating.ru.md).

Install **Application** and **Launcher v4** for a new setup. This includes Python 3.15
for Windows x64, NumPy, Pillow and PyNifly. If you have Launcher v3, the Application
also runs on its bundled Python 3.12. You do not need a separate Python or Blender installation.

The separate Application ZIP lets you update the tool without downloading the Runtime again.

## First installation

For a new installation, extract the Windows x64 `.7z` from the [latest release](https://github.com/Vhodnoylogin/morphbench/releases/latest).
Copy `Morphbench` from `root` to a writable directory. Start
`Morphbench/launcher/morphbench.exe`. To access virtual Data, register that
executable in MO2 and start it there. For a split installation, combine
[Application ZIP](https://github.com/Vhodnoylogin/morphbench/releases/latest) and the Launcher v4 ZIP from the same release.
With Launcher v3 or v4 installed, you can update just the Application.

### Separate ZIPs

For a fresh installation merge both `root/Morphbench/` directories into the following layout.

```text
Morphbench/
  launcher/                  EXE, Python, vendor and entry shim
    morphbench.exe
    mb.py
    runtime-manifest.json
  app/                       application, browser, docs and updater
    mb.py
    update.py
    morphbench.json          created user settings
  plugins/                   installed add-ons and state
  application-manifest.json
```

- **Manual:** merge `Morphbench` from inside both `root` folders into a writable tools
  directory or the game root beside `SkyrimSE.exe` / `SkyrimVR.exe`. For example, use
  `D:\Tools\Morphbench`, not `D:\Tools\root\Morphbench`. Run `launcher\morphbench.exe`.
- **MO2:** install each ZIP as a separate enabled mod, preserving `root/Morphbench`.
  Install optional [Kezyma's Root Builder](https://www.nexusmods.com/skyrimspecialedition/mods/31720).
  Application must be below Launcher in the left pane (higher priority). Build the root
  deployment through Root Builder, then register the deployed game's
  `Morphbench\launcher\morphbench.exe` in MO2 and run it through MO2.

Manual installations work without Root Builder. Keep the program outside `Data`.
See [install-layout.md](install-layout.md) for layout details and automatic App discovery
when Launcher is in a physical mod source and App/plugins are deployed in the game root.

## Updating Launcher to v4

**Update Application to 0.14.0 first.** Use the new Application ZIP's `app/update.py`
with the installed Launcher's Python. Keep a rollback copy. Then replace the entire
`launcher` folder and restore only the old `morphbench.launcher.json`, if present.
Keep `app/morphbench.json` and the complete `plugins` directory. Root Builder users
should update the persistent mod sources. For early releases, see [migration](install-layout.md).

## Update Application

### First update to the modular layout

The updaters shipped with 0.9.0, 0.9.1, 0.10.0, 0.11.0-rc.1 and 0.11.0-rc.2 reject the new nested directories.
For a combined manual installation, stop the server, close the window and extract
the verified Application ZIP into a separate temporary folder. Run the **new** updater
from the installed `Morphbench` directory using your own paths.
Run the second updater command only after the check returns `ok=true`.

```powershell
$update = Read-Host 'Full path to update.py in the extracted Application'
$package = Read-Host 'Full path to the downloaded Application ZIP'
.\launcher\python\python.exe $update --target . --package $package --check --json
if ($LASTEXITCODE -ne 0) { throw 'Package check failed' }
.\launcher\python\python.exe $update --target . --package $package --json
```

This removes obsolete inventoried modules and keeps the Runtime, settings, plugins
and exports. Avoid extracting over the installation. For separate MO2 mods, follow
the Root Builder instructions below.

### Subsequent updates

Keep the downloaded ZIP outside the installation. Save your work, stop the server and
close the launcher. From `Morphbench`, stop/check/update with:

```powershell
.\launcher\python\python.exe .\launcher\mb.py serve --stop
$package = Read-Host 'Full path to the downloaded Application ZIP'
.\launcher\python\python.exe .\app\update.py --check --package $package --json
if ($LASTEXITCODE -ne 0) { throw 'Package check failed' }
.\launcher\python\python.exe .\app\update.py --package $package --json
```

`--check` verifies without applying changes; it may create/use the install lock. Review
its version, Runtime requirement and result. The target defaults from `update.py`, not
from the working directory. `Morphbench` and `Morphbench/app` identify the same installation.
Use `--target "<install>"` only when explicitly selecting another installation.

The updater checks Runtime API/ABI compatibility, inventories and installed owned files.
Modified owned files and concurrent updaters are refused. A running Application holds a
shared lock; an update needs an exclusive lock. Wait for completion before restarting.

For Root Builder, **update the persistent MO2 mod source**, then rebuild deployment.
Sync changed settings/plugins back to their persistent source before clearing deployment;
verify where Root Builder saved them. Deployment/sync/clear are outside the standalone
updater's preservation guarantee. With separate Launcher/App mods, keep a backup,
extract App into a fresh directory and transfer your settings, plugins, exports and
custom files. Keep only the new App active. Extracting over an old version can leave
obsolete modules and duplicate translation keys behind. You can also update a complete
persistent installation with an intact sibling Runtime. An App-only source cannot pass
the updater's Runtime check.

## Preservation and recovery

Only inventoried App files and the narrow launcher shim/translation overlay are replaced.
Obsolete files are removed only when previously App-owned. The updater preserves
`app/morphbench.json`, `launcher/morphbench.launcher.json`, `plugins` including its registry,
generations/state/sessions, custom `addonDirectory`, exports, unknown user files and the
original native Runtime. Both packages deliberately repeat the same App-owned shim and
launcher translations so a separately placed Launcher can start.

Updates use backups and a recovery journal, not an atomic whole-directory swap. If interrupted,
keep the Application stopped, preserve backups/journal and recover from `Morphbench`:

```powershell
.\launcher\python\python.exe .\app\update.py --recover --json
```

Restart only after successful recovery; then check/retry the package. Preserve the installation
and report if recovery reports conflicts or missing backups. Do not edit manifests to bypass checks.

## Existing flat installations and migration

Published 0.8.0 installations keep EXE, `mb.py`, `python`, `vendor`, settings and `addons`
beside one another. They remain supported and accept **flat** Application snapshots:

```powershell
$package = Read-Host 'Full path to the legacy flat Application ZIP'
.\python\python.exe .\update.py --check --package $package --json
if ($LASTEXITCODE -ne 0) { throw 'Package check failed' }
.\python\python.exe .\update.py --package $package --json
```

Cross-layout updates are refused. To migrate a flat split installation or a legacy full archive:

1. Stop it and retain the old folder intact.
2. Install both new structured packages in a **new folder**.
3. Copy `morphbench.json` to `app`, launcher state to `launcher`, and the entire old add-on
   directory including registry/generations/state to `plugins`.
4. Clear `addonDirectory` for the new default or explicitly retain your custom path.
   Relative custom paths use the process working directory, normally `launcher` with the EXE;
   use an absolute path for an external registry.
5. Update the MO2 executable path and verify settings/plugins before continuing.

Do not overlay old program files. Source checkouts without release manifests remain usable;
the updater is for manifested split installations. Native dependency/EXE changes require a
new separately reviewed Runtime and a matching App manifest. Hashes identify bytes, not
signatures or antivirus/Nexus approval. Python/JavaScript remain executable code.
See [building.md](building.md) for package creation.
