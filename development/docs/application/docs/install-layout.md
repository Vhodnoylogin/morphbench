# Portable installation and Root Builder

For a new installation, extract the Windows x64 `.7z` from the [latest release](https://github.com/Vhodnoylogin/morphbench/releases/latest).
Copy `Morphbench` from `root` to a writable directory. Start
`Morphbench/launcher/morphbench.exe`. To access virtual Data, register that
executable in MO2 and start it there. For a split installation, combine
[Application ZIP](https://github.com/Vhodnoylogin/morphbench/releases/latest) and the Launcher v4 ZIP from the same release.
With Launcher v3 or v4 installed, you can update just the Application.

## Optional tools for source projects

Viewing meshes and editing built TRI files, NIF skeletons and colliders only require MorphBench and its libraries.
For project builds and export, install [BodySlide and Outfit Studio 6.2.0 for Skyrim SE](https://www.nexusmods.com/skyrimspecialedition/mods/201) separately.
Add the `CalienteTools/BodySlide` directory with the original programs and `res` to your [field sources](fields.md).

| Operation | External programs run by MorphBench |
|---|---|
| Read a project or compare existing output | None |
| Build a preset without field edits | BodySlide |
| Export edited fields as a project ZIP | Outfit Studio |
| Build and verify edited fields | Outfit Studio, then BodySlide |

## Installing separate components

Application uses a structured layout with Morphbench Launcher v4.
The versions are independent, and Application retains the released v1/v2 adapters.
To move an existing flat 0.8.0 installation to the structured layout, use a fresh folder.

Extracting over an older installation can leave obsolete files behind.
The Morphbench and Nifly source archives are for developers only.

```text
Morphbench/
  launcher/                  EXE, Python, vendor and entry shim
    morphbench.exe
    mb.py
    runtime-manifest.json
  app/                       application, browser assets, docs and updater
    mb.py
    update.py
    morphbench.json          user settings, not application-owned
  plugins/                   add-ons and their registry/generations
  application-manifest.json  App ownership and Runtime API/ABI requirement
```

Both split ZIPs start at `root/Morphbench/`. For manual installation, copy `Morphbench`
from inside `root` into a writable tools folder or beside SkyrimSE.exe / SkyrimVR.exe.
Run `Morphbench/launcher/morphbench.exe`. Do not copy the literal `root` directory
into the game folder or put these files under Data.

For MO2 installation, [Kezyma's Root Builder](https://www.nexusmods.com/skyrimspecialedition/mods/31720)
is **optional**: it deploys `root/` contents into the game root. Install both ZIPs as
separate enabled mods, preserving their `root/Morphbench` tree. Put Application below Launcher
in MO2's left pane (higher priority), so its shared entry shim and translations win when a
future Application update changes them. Build through Root Builder before launch;
configure the executable as `Morphbench/launcher/morphbench.exe` in the
deployed game root. Launch through MO2 to inspect virtual Data. Ordinary Data VFS alone
does not deploy root files. Manual/external installations need no Root Builder.

Both packages include the same small Python entry shim and launcher translations. This
deliberate overlap also lets the Launcher run from its physical MO2 mod directory while
Application is deployed elsewhere. These files are App-owned. Each published Runtime
inventory is immutable. Launcher v4 has its own native identity; antivirus or moderator
approval is not implied.

The shim honors an explicit absolute `MORPHBENCH_APP`, then looks for sibling `../app`.
Otherwise it checks exact game-root ancestors and registered Skyrim installations for
`Morphbench/app` with installation metadata. It requires one complete candidate and
refuses ambiguity instead of choosing SE or VR by order. It never scans drives or
resolves virtual paths into individual mod directories. The selected App uses the
launcher's exact Runtime, and defaults its plugin directory to `plugins` beside `app`.
An explicit nonempty `addonDirectory` setting retains its existing behavior.

When using Root Builder 5.1.1, register the **deployed game-root executable** if you need
arguments such as `--start` or `--root`. Its redirect from a physical mod-source EXE does
not reliably forward those arguments. A source EXE can still open the normal launcher UI.

The EXE retains the existing user flags: `--start` and `--root` retain their meaning.
`MORPHBENCH_APP` is a process environment override for ambiguous installations.
Application owns the window, options, discovery and server. The native v4 host only
starts its bundled Python/shim, waits and returns the exit code. Startup checks the
Runtime API/ABI, requested host protocol, every Runtime hash and the bundled interpreter.
Compatible Runtime versions do not require an Application rebuild.

## Updates and old installations

For upgrades from 0.9.x, 0.10.0, RC1 or RC2 use the **new**
[updater from the Application ZIP](updating.md). Older path checks reject
the new subdirectories. Close the server and launcher before updating.

Only inventoried App files and the narrow launcher shim/translation overlay are replaced.
Settings, `plugins`, launcher state, user exports and native Runtime files are preserved.
Targets `Morphbench` and `Morphbench/app` share the same lease and recovery transaction.
Use `--recover` instead of `--package` for explicit recovery.

Update the persistent MO2 mod source, then rebuild Root Builder's deployment. Do not update
a temporary deployment that Root Builder will later clear. First sync changed settings and
plugins back into the mod source using Root Builder. If Launcher and Application are separate
mods, use the updater with an intact sibling Runtime or replace the inventoried Application
files from a clean extraction. Preserve settings, plugins and custom translations. Extracting
over older sources can leave obsolete modules and duplicate translation keys. Temporary deployment cleanup is outside Morphbench's
standalone updater preservation guarantee.

Flat installations still use their original EXE, settings and `addons` directory or explicit
custom path; they accept flat App snapshots. Cross-layout in-place updates are refused.
For migration, retain the old installation and extract both structured ZIPs into a new folder.
Copy `morphbench.json` into `app`, launcher state into `launcher`, and the entire old add-on
directory including registry/generations into `plugins`. Clear `addonDirectory` for the new
default or deliberately retain a custom path. As before, a relative custom path is relative
to the process working directory (normally `launcher` when started by the EXE); use an absolute
path to keep an external registry unambiguous. No installation is automatically moved or reset.

## Moving to Launcher v4

Follow the [Application update](updating.md) first. Launcher v4 requires Application 0.14.0.
Close the server and launcher. Keep a rollback copy. Replace the entire `launcher` directory
and restore only `morphbench.launcher.json` from the old one, if present. Retain `app/morphbench.json`
and the entire `plugins` directory. With Root Builder, update the persistent mod sources
before deploying. You can also keep Launcher v3.

## First upgrade from Application 0.8.5 / Launcher v1

Stop the server and close the launcher. Keep a rollback copy. Extract the new Application
ZIP into a temporary folder. Use its **new** updater with the old bundled Python:

```powershell
& "<old Morphbench>\launcher\python\python.exe" "<extracted App>\root\Morphbench\app\update.py" --target "<old Morphbench>" --package "<new Application ZIP>" --check --json
& "<old Morphbench>\launcher\python\python.exe" "<extracted App>\root\Morphbench\app\update.py" --target "<old Morphbench>" --package "<new Application ZIP>" --json
```

The old 0.8.5 updater cannot read schema 2. The new updater can read the old installation
and removes obsolete inventoried App files transactionally while preserving settings/plugins.
Update Application first. Application 0.14.0 retains the v1 adapter. Then replace the `launcher` folder
with clean v4 as described above, retaining only your launcher state
(`morphbench.launcher.json`) if present. Keep any older custom state filename in the
rollback copy until verified. Do not merge old native/developer files into v4.
Historically, Application 0.8.6 introduced the schema-2/v2 transition; no intermediate
0.8.6/v2 installation is required for this upgrade.

With separate MO2 mods, preserve user files and replace the persistent package sources,
then rebuild Root Builder; Application must win the shared shim/translation files. A
fresh structured folder with both new packages and copied user state is also supported.
Later compatible Launcher versions and their inventory hashes are accepted without another
Application release. Normal App-only updates keep using the installed updater.
