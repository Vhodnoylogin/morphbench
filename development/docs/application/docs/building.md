# Building and releasing Morphbench

Build the application against the pinned Launcher v4. VRIF Player Slots ships as a separate plugin.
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

Check a fresh Launcher v4 and an [Application update](updating.md) on an existing
official Launcher v3. Verify native hashes, removal of retired Application paths
and preservation of settings and plugins.

`development/tools/release-build/build.cmd` without arguments uses the installed
.NET Framework compiler for development. See below for the release EXE.
Launcher v4 (4.0.0.0) starts its own interpreter and `launcher/mb.py`. To run source
code, stage `python/`, `vendor/` and the shim beside the EXE, then set an absolute
`MORPHBENCH_APP` pointing at `development/src/main/application`.
[Protocol 1](launcher-protocol.md) retains the released adapters.

`runtime-lock.json` pins a build input. At startup the Application checks ABI support,
host protocol and the installed Runtime inventory separately. Historical schema 1
applications require their exact ID and hash.

## Reuse the pinned native package

Download the exact archive URL in `development/tools/release-build/runtime-lock.json`, verify its SHA256 and
extract `root/Morphbench/launcher`. Do not modify its inventoried files. Package it with:

```text
python development/tools/release-build/release.py --package runtime --runtime-from <extracted-launcher> --runtime-version 4 --out <output>
python development/tools/release-build/release.py --package application --runtime <extracted-launcher>/runtime-manifest.json --version <version> --out <output>
```

The builder checks Runtime ID, content hash and Python version against the source pin.
Both split archives use `root/Morphbench/`; their small shim/translation overlap is
Application-owned. Application contains no native binaries and accepts compatible API/ABI.
`--layout flat` remains available for existing flat installations; the normal published
format is structured. Do not perform in-place cross-layout updates.

## GitHub packages

The compiler embeds the Windows manifest byte for byte. The build stages this XML
with LF line endings. The packager uses LF for application text and retains CRLF
for the license and shared launcher files to match the pinned launcher ZIP.
The source checks still compare checkout files with the named Git commit before
packaging. Vendor files, executables and existing archives keep their original bytes.

The release tag identifies the verified application source. In the file names
below, use the version from the application manifest. Use
`morphbench-<version>-win64.7z` for a fresh install or
`morphbench-application-<version>.zip` for the updater.

Attach the original Launcher ZIP to every GitHub application release, even
when its version stays the same. For separate mod entries, pair the application
with the original launcher. Users with a compatible Launcher can update only
the Application.

For v4 use `morphbench-launcher-v4-win64.zip` with the hash from `runtime-lock.json`.
Keep the [original v3 archive](https://github.com/Vhodnoylogin/morphbench/releases/tag/launcher-v3) for migration tests.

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

A change to the EXE, interpreter or native library needs a new ID. To reproduce v4,
check out `sourceCommit` from `runtime-lock.json`, before that ID was locked.
The current branch reuses the qualified ZIP and refuses to mint a second v4.

Run PowerShell at the repository root. Set `$work` to a new empty directory, `$csc` to
Roslyn from Visual Studio 2026 and `$iconPython` to Python with Pillow 13. Place the three
`artifact` files from `development/tools/release-build/dependencies.json` in `$archives`.
Omit `--dependencies-from` to fetch them from the pinned URLs. Both paths check SHA-256
before unpacking. Nifly requires Git, MSVC 14.51.36231 x64 and Windows SDK 10.0.26100.0.

```powershell
$tools = "development/tools/release-build"
$native = Join-Path $work "native"
$seed = Join-Path $work "seed"
$pack = Join-Path $work "packages"
$tag = "0.14.0"
$rev = git rev-parse HEAD
$env:MORPHBENCH_LANG = "en"
python -IB "$tools/build-nifly.py" --out "$native"
if ($LASTEXITCODE) { throw "Nifly build failed" }
python -IB -m zipfile -e "$native/morphbench-nifly-corresponding-source.zip" "$work/source"
if ($LASTEXITCODE) { throw "Source extraction failed" }
$pyn = "$work/source/PyNifly/io_scene_nifly"
Copy-Item -LiteralPath "$native/NiflyDLL.dll" -Destination "$pyn/NiflyDLL.dll"
& "$tools/build.cmd" "$csc" "$iconPython"
if ($LASTEXITCODE) { throw "Host build failed" }
python -IB "$tools/release.py" --package full --stage-only --pynifly "$pyn" --dependencies-from "$archives" --version $tag --out "$seed" --source-commit $rev
if ($LASTEXITCODE) { throw "Native staging failed" }
python -IB "$tools/release.py" --package runtime --new-runtime --runtime-version 4 --runtime-from "$seed/morphbench-$tag" --out "$pack" --source-commit $rev
if ($LASTEXITCODE) { throw "Packaging failed" }
```

Use the Python modules from the corresponding source archive. This preserves the
upstream bytes across Git checkout line-ending settings. To check an offline rebuild,
extract that ZIP into a clean directory, run `python -IB build-nifly.py --out .` there
and compare the DLL hash. Qualify the exact ZIPs and their installation. Pin the new
hashes, URLs, commits and identity in `runtime-lock.json` and keep the earlier ID in
`priorIds`. Attach the matching Nifly source ZIP beside the Launcher on GitHub.

## Runtime-only user archives

| Component | Source and API | Use |
| --- | --- | --- |
| CPython 3.15.3 | [Embeddable Windows x64](https://www.python.org/downloads/release/python-3153/) | `python/python.exe` starts `launcher/mb.py`. Python 3.12 remains supported for existing Launcher v3. |
| NumPy 2.6.0 | [Windows wheel](https://pypi.org/project/numpy/2.6.0/) | Geometry, skinning and contact analysis, including OpenBLAS libraries shipped in the wheel. |
| Pillow 13.0.0 | [Windows wheel](https://pypi.org/project/pillow/13.0.0/) | `PIL.Image` for PNG exports and `PIL.ImageDraw` for the generated host icon. |
| PyNifly V30.4.0 | [Python and native wrapper](https://github.com/BadDogSkyrim/PyNifly/tree/17b9b88ae788944b032c497a8113b7666865f79f), [Nifly](https://github.com/BadDogSkyrim/nifly/tree/8b43aaa022c4dec8edd0985630cb101ea9785d92) | `pyn.pynifly.NifFile` for NIF, `pyn.havok_packfile` for HKX, `tri/trifile.py` for face TRI. The app decodes sparse TRIP to preserve small displacements. |
| BodySlide + Outfit Studio 6.2.0 | [Upstream CLI](https://github.com/ousnius/BodySlide-and-Outfit-Studio/releases/tag/v6.2.0) | Optional local tools. Outfit Studio writes projects with XML automation. BodySlide builds NIF and TRI pairs using the [selected preset](fields.md). |
| Skyrim Autotest | [SDK and test runner](https://github.com/Vhodnoylogin/skyrim-autotest) | External game checks only. No SteamVR driver, game observer or test mesh is bundled. |

Keep all licences, SBOMs, runtime modules and standard library bytecode.
`runtime_archives.py` narrows wheel records after filtering and checks the complete
`python/` and `vendor/` partitions. The host and DLL are checked independently.
Keep fixtures, compilers and BodySlide projects outside the user archives.
The corresponding source includes both upstream licences and source trees.
See [GNU FAQ](https://www.gnu.org/licenses/gpl-faq.en.html#SourceAndBinaryOnDifferentSites).

## Qualification and publication

Run `python development/src/test/run.py`. Native tests compile the actual minimal C# host and
exercise argv/cwd/environment, fixed interpreter, startup failures, waiting and exit
codes without showing windows. Python session/hidden Win32 tests cover ownership,
close races, parent death/PID reuse and controls without desktop interaction. Also verify the
assembled archives using their bundled interpreter: imports, CLI/HTTP, native window,
NIF/TRI/PNG, legacy v1/v2 adapters, App-first migration to v4, repeated updates and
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
