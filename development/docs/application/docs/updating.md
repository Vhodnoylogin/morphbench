# Updating MorphBench

For the first installation use the [Windows 7z](install-layout.md).
The Application ZIP updates an existing installation, including one that uses Launcher v3.
It contains no interpreter, compiled libraries or package installer. Updating the application
leaves your NIF library and Python packages in place. To change the NIF library as well,
use a fresh Windows 7z and copy your settings and plugins after testing it.

## Update Application

1. Save your work. Stop the server with `python app/mb.py serve --stop` and close any launcher.
2. Keep the downloaded Application ZIP outside the installation. Extract a copy to a new
   temporary directory. Use its `root/Morphbench/app/update.py`. Older updaters can reject
   the newer module paths, especially in 0.9.x, 0.10.0 and early 0.11.0 candidates.
3. In your current `Morphbench` directory run the check. For Launcher v1, v2 or v3 with
   bundled Python, set `$py = ".\launcher\python\python.exe"` instead. Use the same
   interpreter for the entire update.

```powershell
$py = "python"
$update = Read-Host 'Full path to update.py in the extracted Application'
$package = Read-Host 'Full path to the Application ZIP'
& $py $update --target . --package $package --check --json
if ($LASTEXITCODE -ne 0) { throw 'Package check failed' }
& $py $update --target . --package $package --json
```

Review `ok` and the reported version before restarting. `--check` can acquire the
installation lock. Concurrent sessions and modified owned files block an update.
`--target` selects the installation explicitly. Without it the updater selects its own directory.
Keep the launcher and its matching files intact. A missing part of v3 is reported as an error.

## Preservation and recovery

The updater tracks Application files, the legacy shim and its translations. It removes obsolete
owned files and preserves settings, browser plugins and their registry, exports, unknown user files,
`packages`, `vendor` and the installed legacy runtime. If an update is interrupted, keep its backups
and journal and run the extracted updater with the same interpreter and destination.

```powershell
& $py $update --target . --recover --json
```

Resume after successful recovery. If backups are missing or conflicts remain, keep the files for
inspection. Avoid manual edits to the manifests.

When using Root Builder, sync changes back before clearing deployment.
Update the persistent mod, verify settings and plugins there, then rebuild.
With separate Launcher and Application mods, keep a backup and switch to a clean
Application mod with the preserved user files. The updater cannot protect files
removed by an external deployment tool.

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

1. Stop the old installation and keep it intact.
2. Extract the Windows 7z into a new directory. To continue using v3, install both ZIPs as described in the [installation guide](install-layout.md).
3. Transfer `morphbench.json` into `app`, launcher state into `launcher` if applicable, and all of `addons` including the registry and generations into `plugins`.
4. Review `addonDirectory`. An empty value uses the new default. Use an absolute path for an external plugin registry.
5. Update the MO2 entry and check your settings and plugins.
