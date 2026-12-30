# Building and releasing MorphBench

Run from a clean checkout on Windows x64. Build the Application and the Windows 7z
for an installed CPython. Keep the original Launcher v3 available separately for
compatibility. VRIF Player Slots, test meshes, game providers and external editors
stay outside these packages.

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

## Inputs and build

Use CPython 3.12–3.15 x64, Git, 7-Zip on PATH, Visual Studio with MSBuild and the C++
workload for x64. The exact toolset, Windows SDK, wrapper and library commits and DLL
hash are in `development/tools/release-build/dependencies.json`. The native recipe
uses `vswhere` or an explicit `--msbuild` path. `build-nifly.py` checks out PyNifly and
nifly, archives the corresponding source and builds the x64 static-runtime NiflyDLL.
The Windows packager verifies both the source archive and the compiled DLL.
`requirements.txt` lists hashes for binary NumPy and Pillow wheels for the supported
Python versions. No interpreter or wheels are embedded in the application.

Use an empty work directory. Place the [published Launcher v3 and matching Nifly source ZIP](https://github.com/Vhodnoylogin/morphbench/releases/tag/v0.13.0)
in its `legacy` subdirectory, in their original bytes. `runtime-lock.json` records the
URLs, hashes, source commit and runtime identity. Leave legacy and newly built sources
in different folders. Run each step from the repository root and stop on error.

```powershell
$tools = "development/tools/release-build"
$work = Join-Path $PWD "target/installed-python"
$tag = "0.14.0"
$rev = git rev-parse HEAD
$native = Join-Path $work "native"
$out = Join-Path $work "assets"
$legacy = Join-Path $work "legacy"
$app = Join-Path $work "application/morphbench-application-$tag.zip"
$launcher = Join-Path $legacy "morphbench-launcher-v3-win64.zip"

python -IB "$tools/build-nifly.py" --out "$native"
python -IB "$tools/release.py" --version $tag --source-commit $rev --out "$work/application"
python -IB "$tools/release.py" --package windows --application-from "$app" --pynifly "$native" --out "$out"
Copy-Item -LiteralPath "$legacy/morphbench-nifly-corresponding-source.zip" -Destination "$out"
python -IB "$tools/release.py" --package github --application-from "$app" --runtime-from "$launcher" --pynifly "$native" --out "$out"
Get-Content -LiteralPath "$out/SHA256SUMS.txt"
```

## Qualification and publication

`--package github` stages local files and checks the Windows 7z against a fresh build.
Expect a 7z, an Application update ZIP, the original v3 ZIP, two source ZIPs and
`SHA256SUMS.txt`. The new DLL's source archive is `morphbench-pynifly-30.4.0-source.zip`.
The unversioned `morphbench-nifly-corresponding-source.zip` belongs to v3.
The optional `development/tools/release-build/build.cmd` builds the compatibility host
for testing in `target/launcher`. Always distribute the pinned v3 ZIP.

- Run `python development/src/test/run.py` with NumPy and Pillow installed. Point test
  discovery at a full PyNifly source directory including `tri/tripfile.py` for comparison
  tests. MorphBench's TRIP reader runs independently in the Windows archive.
- Extract the exact 7z and verify the installed interpreter, CLI, browser, API, PNG,
  NIF/TRI, MO2 paths and optional source-project tools. Check a clean package install
  and an [update](updating.md) of a previous installation with Launcher v3.
  Confirm the original launcher, settings and plugins survive.
- Exercise the three physics panels and all eight layer combinations. Reload exported
  NIF, CBPC TXT, FSMP XML and JSON workspace on the same skeleton. Compare edits,
  weight and visibility. Report game and MO2 observations separately.
- Record archive hashes and commit. Publish only approved, tested assets and their
  sources. Keep previous releases intact. Preserve dependency notices, source pins and
  moderation records. Never include credentials, machine settings or live saves.
