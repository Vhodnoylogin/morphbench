# Optional Morphbench companion

Use `morphbench.offline/1` to attach file-based NIF/TRI observations to an Autotest report. It can run before a game test or against preserved inputs afterward. Run the companion explicitly from the operator or agent workspace. A game order cannot invoke it.

## Set up the external tool

Use Python 3.11+ for the companion and a clean Windows x64 installation of
[MorphBench 0.11.0](../../../../../../README.md) with Launcher v3. The complete
7z includes the runtime. For split installation, follow the
[layout guide](../../../../../docs/application/docs/install-layout.md).
Initialize default settings in that copy, then close it. Keep `pynifly` and
`addonDirectory` empty in `app/morphbench.json`. The companion verifies both
manifests, the bundled Python and PyNifly, and rejects local add-ons or
unlisted files. Earlier checks used Application 0.8.8 and a staged 0.8.9.

From the MorphBench repository root, save a pin for the approved installation. Reapprove the manifests and settings when upgrading Morphbench.

```powershell
$companion = 'development/src/test/game/plugins/semantic-companion/run.py'
$tool = 'D:/Autotest-tools/Morphbench'
$work = 'D:/Autotest-artifacts/morph-check'
python -B -X utf8 $companion pin --tool-root $tool | Set-Content -Encoding utf8NoBOM "$work/morphbench.pin.json"
```

The `pin` command describes the files you acquired. Verify their origin independently before approval. Use a trusted copy of Morphbench and keep it idle while the companion runs. The `inventory-sha256-before-and-after` receipt confirms matching filesystem inventories at the two checks. It cannot detect files swapped and restored during execution or attest the bytes loaded in memory. Windows system libraries are outside the inventory.

## Collect evidence

Place the selected NIF and TRI under an input directory. Copy [strain.request.json](strain.request.json) to your test workspace and enter their relative paths and SHA-256 values, the morph selector, the amount, and the geometric strain threshold. `Get-FileHash -Algorithm SHA256` gives the input hashes. Use lower-case hex in the request. The output directory must be new, with an existing parent, and outside the installation and input directories.

```powershell
python -B -X utf8 $companion observe --tool-root $tool --tool-pin "$work/morphbench.pin.json" `
  --input-root "$work/inputs" --request "$work/strain.request.json" --output "$work/strain-evidence"
```

| Operation | Request fields after `schemaVersion`, `extension`, and `operation` |
| --- | --- |
| `summary` | `inputs` with both explicit file pins |
| `morphs` | `inputs` and optional `morph`. Omitting the selector lists morph statistics for all shapes. |
| `strain` | `inputs`, `morph`, `amount` between −16 and 16, and `threshold` between 0 and 10 |
| `runtime-physics` | No additional fields. Receipt has status `unavailable` and reason `runtime-physics-needs-game-evidence`. |

The temporary evidence directory contains the original request, a versioned receipt, and the raw Morphbench output when returned and verified. The receipt records input pins, the tool version and manifest pins, and the raw output hashes. Keep the fixture recipe, input hashes and measured results in the test record. Remove temporary output once verified. Exit code 0 means Morphbench returned a verified observation. Empty morph results represent zero matching rows. Set the test's acceptance criteria separately. Exit code 2 represents unavailable evidence or a refused request.

`strain` measures geometry from the files. A claim about CBPC or FSMP contacts, timing, or solver behavior still needs observations from the game and the active physics provider.

## Offline verification

From this directory run `python -I -B -m unittest discover -s . -p test_morphbench_companion.py`.
The wrapper delegates calculations to the pinned MorphBench tool. It does not implement a second strain solver.

The packaged 0.11.0 check used a single NIF triangle with vertices
`(0,0,0)`, `(2,0,0)`, `(0,2,0)` and a TRIP morph `Up` moving the first
vertex by `(0,0,3)`. At amount 1 and threshold 0.25, two of the three edges
exceed the threshold. The measured maximum strain of 0.803 agrees with
`sqrt(13)/2 − 1` after rounding. Both a wrong NIF digest and a request for
runtime physics returned unavailable. The installation pins remained equal.

## Source

Adapted from Skyrim Autotest at `d0bdb4f0210ca54bff7ce8a16d033f6e70bc9fea`.
The transferred sources and tests retain the MIT license, copyright 2026 Vhodnoylogin.
