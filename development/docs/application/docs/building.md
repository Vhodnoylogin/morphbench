# Building and releasing Morphbench

Build the application against the pinned Launcher v3. VRIF Player Slots ships as a separate plugin.
Keep published Runtime inventories unchanged. Exclude test meshes and skeletons
from user packages. Record browser and package validation separately.

Run commands from the repository root. Production code lives in `development/src/main/application/`,
tests and fixtures in `development/src/test/`, generated output in ignored `target/`
or an explicit build folder.

## Branches and releases

Create `develop` from the primary branch, `main`. Start each independent feature
on its own `dev/<feature_name>` branch from `develop`. For each release, create
a temporary `release_<version>` branch from `develop` and merge all completed
features selected for that release. Leave other work on its own branches.

Push working and release branches at checked milestones. After each merge,
verify that the release branch contains the complete feature. Then delete the
feature branch locally and from the remote if pushed.

Build and test the combined candidate on the release branch. For each correction,
start a new `dev/<change_name>` at the current release tip. Verify the fix, merge
it back, check the merge and remove the working branch. Rebuild and retest.

Wait for owner review and explicit release authorization before merging into
`main` or updating `develop`, unless the owner grants standing permission.
After release, synchronize `develop` with `main`. Verify both contain the released
commits, then delete `release_<version>` locally and from the remote if pushed.
Keep the tag and history.

## Native host and compatibility

Check the modular package on a fresh Launcher v3 and over an older Application
using the [new updater](updating.md). Verify the Runtime file hashes, removal of
retired inventory paths and preservation of user data.

Build with `development\tools\release-build\build.cmd`. It uses the installed .NET Framework compiler;
Pillow draws the generated icon. Output is `target/launcher/morphbench.exe`.
Launcher v3 is assembly version 3.0.0.0 and speaks minimal host protocol 1.
[The native contract](launcher-protocol.md) leaves only fixed bundled Python/shim startup,
argv quoting and wait/exit code in C#. Source execution requires staging the pinned
Runtime's python/ and vendor/ plus the App-owned launcher/mb.py beside the built EXE;
set MORPHBENCH_APP to absolute development/src/main/application. A bare EXE no longer searches system Python.
Existing App options remain supported by the shim/controller. Released v1/v2 adapters
remain available. A v3 Runtime also requests launcherHostProtocol 1; update App first.

`runtime-lock.json` is an exact **build dependency pin**, not a runtime compatibility rule.
Application schema 2 declares API/ABI compatibility; a compatible future Runtime can have
another version and inventory hash without rebuilding Application. Runtime verifies its
own complete inventory independently. Historical App schema 1 remains exact-pinned.

## Reuse the pinned native package

Download the exact archive URL in `development/tools/release-build/runtime-lock.json`, verify its SHA256 and
extract `root/Morphbench/launcher`. Do not modify its inventoried files. Package it with:

```text
python development/tools/release-build/release.py --package runtime --runtime-from <extracted-launcher> --runtime-version 3 --out <output>
python development/tools/release-build/release.py --package application --runtime <extracted-launcher>/runtime-manifest.json --version <version> --out <output>
```

The builder checks Runtime ID, content hash and Python version against the source pin.
Both split archives use `root/Morphbench/`; their small shim/translation overlap is
Application-owned. Application contains no native binaries and accepts compatible API/ABI.
`--layout flat` remains available for existing flat installations; the normal published
format is structured. Do not perform in-place cross-layout updates.

## GitHub packages

The release tag identifies the verified application source. In the file names
below, use the version from the application manifest. Use
`morphbench-<version>-win64.7z` for a fresh install or
`morphbench-application-<version>.zip` for the updater.

Attach the original Launcher ZIP to every GitHub application release, even
when its version stays the same. For separate mod entries, pair the application
with the original launcher. Users with a compatible Launcher can update only
the Application.

- [Launcher v3](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3)
  supplies the unchanged native package as `morphbench-launcher-v3-win64.zip`, tagged at the exact native
  source commit `ac15b242dbe1013d2c46a521fb6fad1f03161b52`.

Keep the original URLs and hashes in `runtime-lock.json`. From the repository
root, set `$app` to the tested Application ZIP, `$launcher` to the pinned Launcher
ZIP and `$stage` to an empty staging directory. Use absolute paths. Combine
the packages and extract the resulting ZIP into a fresh directory.

```powershell
python development/tools/release-build/release.py --package combined --application-from "$app" --runtime-from "$launcher" --out "$stage"
if ($LASTEXITCODE -ne 0) { throw 'Combined package failed' }
```

From the extracted directory containing `root`, read the version from the
manifest. Use a new 7z path to avoid updating an existing archive.

```powershell
$version = (Get-Content -Raw -LiteralPath root/Morphbench/application-manifest.json | ConvertFrom-Json).version
$archive = "../morphbench-$version-win64.7z"
if (Test-Path -LiteralPath $archive) { throw 'Archive already exists' }
7z a -t7z -mx=9 -mtc=off -mta=off -mtm=off "$archive" root
if ($LASTEXITCODE -ne 0) { throw '7z creation failed' }
7z t "$archive"
if ($LASTEXITCODE -ne 0) { throw '7z verification failed' }
```

Extract the 7z separately and compare every path and SHA-256 against the
staged tree. Place the tested 7z and `morphbench-nifly-corresponding-source.zip`
in the release directory. From the repository root, set `$app` to the tested
Application ZIP, `$launcher` to the exact download pinned in `runtime-lock.json`
and `$out` to that directory. Use the original ZIP even if the older download
has "runtime" in its name. A rebuilt archive can have a different hash.

```powershell
$assets = @(python development/tools/release-build/release.py --package github --application-from "$app" --runtime-from "$launcher" --out "$out")
if ($LASTEXITCODE -ne 0 -or $assets.Count -ne 5) { throw 'Incomplete GitHub release' }
```

The command checks the split packages, the pinned Launcher and Nifly hashes,
and the 7z signature. It stages the two ZIPs and `SHA256SUMS.txt`, then returns
the five upload paths. Add `--list` for a preview without writing files.
Use only these five paths for the GitHub release and compare their hashes after
upload. On Nexus, keep the two downloads separate and leave an unchanged
Launcher in place.

## Deliberately create a new Runtime

A different EXE, interpreter or native dependency requires a new identity, qualification
and moderation upload. Never overwrite a released ID or asset. Prepare a fresh full seed
with the new EXE, `python/`, `vendor/`, licence/notices/dependency statement and `manifest.json`
stating its actual Python. Keep the old seed unchanged. Commit the source first, then:

```text
python development/tools/release-build/release.py --package runtime --new-runtime --runtime-from <fresh-seed> --runtime-version <new-runtime-version> --source-commit <exact-40-hex-commit> --out <output>
```

`--new-runtime` refuses the frozen v1 ID and the current source lock's identity. It is
only for a fresh seed with no Runtime manifest. It emits new contract metadata, removes
known developer-only contents, checks native provenance before asserting upstream identity,
and checks finished ZIP entries/hashes against the exact inventory plus App-owned overlay.
After qualification, record the new inventory/archive hashes, Python, archive URL and
native source commit in `runtime-lock.json`. Commit this pin and build Application from
that exact committed source. Reused Runtime builds must then match the new lock.

`--source-commit` defaults to verified Git HEAD. Source and build links in package notices
refer to that immutable revision. Application requires the production tree and selected
inputs to match that commit. Do not claim a later source revision built an older EXE.
Do not edit package bytes after qualification; changed bytes are a new candidate.

## Runtime-only user archives

Keep executable/runtime dependencies, interpreted Python/JS, required assets, manifests,
licence/copyright notices and brief installation/source-availability instructions.
Packaged README files are short installation instructions, separate from the full source
guides. `SOURCE.md` identifies exact App source. Extra C#/C++ sources, compilers, build
recipes, tests, type stubs, caches and standalone embedded icon inputs stay on GitHub.
Developer-only `building` and `launcher-protocol` guides are not selected into App.

Required stdlib bytecode, native extensions and wheel licence/SBOM files remain. Do not
remove imports merely because a filename contains "test". New Runtime pruning is tested
against actual dependency imports and file operations; a manifest alone proves neither
minimality nor functionality. A legacy full seed can be prepared with `--package full`;
its dependencies come from `dependencies.json`. Full builds still require matching Windows
x64 Python major/minor, a built EXE and the stated external PyNifly folder.

Python, NumPy, Pillow and PyNifly licences/provenance remain in Runtime notices.
PyNifly Python files use V28.1.0 source `934fbbfbb41b63ed636d44afa957ec98d7fb0803`.
The new DLL builds that wrapper against Nifly `8a57cdef83aa97a976b4e317aa5cc2a1fa7fd88d`,
with compiler/static CRT settings in `dependencies.json`. This is a new source-accounted
build, not a reproduction of Runtime v1's historical DLL. Build and generate matching source:

```text
python development/tools/release-build/build-nifly.py --out <native-build>
```

The recipe fetches exact commits, generates a static CRT project and records the actual
output hash. Separate `morphbench-nifly-corresponding-source.zip` includes both native
source inputs, licences, metadata and recipe; it can build without fetching their Git
repositories. This developer asset stays on GitHub, never inside Runtime. Required
half/Miniball notices ship with the DLL. Minimality does not waive source obligations.

These are the dependency's C/C++ sources, not duplicate Morphbench sources. Morphbench
Git tracks the pins and build recipe, not those upstream source trees. Users only need
both Application and Launcher packages from GitHub or Nexus; this source asset is for rebuilding and
auditing the bundled DLL and preserves access to its matching source separately.

Upstream source and licence: [PyNifly at the wrapper commit](https://github.com/BadDogSkyrim/PyNifly/tree/934fbbfbb41b63ed636d44afa957ec98d7fb0803)
and [Nifly at the library commit](https://github.com/BadDogSkyrim/nifly/tree/8a57cdef83aa97a976b4e317aa5cc2a1fa7fd88d).
Both are GPLv3; preserve licences and author notices. A third-party source link is an
allowed distribution route when it supplies equivalent access to the corresponding
source and remains available while binaries are distributed; see the
[GNU FAQ](https://www.gnu.org/licenses/gpl-faq.en.html#SourceAndBinaryOnDifferentSites).
Our optional snapshot also includes the build recipe used for this DLL and keeps the
pinned inputs available without depending solely on upstream repository availability.

## Qualification and publication

Run `python development/src/test/run.py`. Native tests compile the actual minimal C# host and
exercise argv/cwd/environment, fixed interpreter, startup failures, waiting and exit
codes without showing windows. Python session/hidden Win32 tests cover ownership,
close races, parent death/PID reuse and controls without desktop interaction. Also verify the
assembled archives using their bundled interpreter: imports, CLI/HTTP, native window,
NIF/TRI/PNG, legacy v1/v2 adapters, App-first migration to v3, repeated updates and
preserved settings/plugins. Qualify Morphs and the three Physics tabs.
Load a skeleton, CBPC TXT and FSMP XML, edit geometry and check all eight layer combinations.
Check point placement after orbiting. Download and reopen each file, then restore the combined
JSON on the original skeleton and compare edits, weight and layer visibility.
Body Slots has no built-in tab. Configuration editing and static geometry do not qualify provider runtime behavior.
Record actual final archive hashes and source commits before publication.
Actual MO2/usvfs qualification is a separate observation; synthetic discovery is not it.

Publish corresponding source on `main` and output as GitHub/Nexus downloads. Preserve
historical releases. On Nexus use descriptive version-free file display names and separate
version fields; Application is Primary, Launcher another Main file, Root Builder optional.
An upload, quarantine status and moderation clearance are separate facts. A new native
upload can still be quarantined. Keep routine future App work outside the frozen native
package to avoid reuploading identical EXE/dependency bytes.

## Package provenance

Cross-link Application and Launcher releases. Identify the exact build revision of a reused
Launcher. Preserve assets referenced by dependency pins or moderation requests, historical
receipts and original owner posts. Independently released plugins retain their own repositories.
Pin shared dependencies and verify redistribution rights. Record origin, license and purpose
for authoritative binary inputs. Keep credentials, machine settings and live saves outside Git.
