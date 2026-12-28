# MorphBench FSMP frame test plugin

This test belongs to MorphBench. It measures the live local frames of the RF11/RF12
constraint and other Generic6DofSpring2 links selected by the test. The game plan and
comparison stay in the MorphBench game suite. The upstream actor binding, lifecycle,
timestamp checks and transport remain in Skyrim Autotest. `frames.patch` contains
the additional C++ sampling, serialization and native controls. `inputs.json`
pins the upstream sources and the three patched outputs with LF line endings.

## Build outside the game

Use Windows x64, a Visual Studio 2026 x64 developer shell, Git, Python 3.11+ and
a trusted [Skyrim Autotest checkout](https://github.com/Vhodnoylogin/skyrim-autotest/tree/d0bdb4f0210ca54bff7ce8a16d033f6e70bc9fea)
or its extracted developer kit. Use the kit's plugin SDK toolchain JSON. In addition
to DevBench, CommonLib and their normal dependencies, supply these local inputs.

* Include Bullet 3.25 single-precision headers (the directory containing
  `BulletDynamics`) and define `BT_USE_SSE_IN_API`. Link `LinearMath.lib`,
  `BulletDynamics.lib` and `BulletCollision.lib` for the native controls.
* Include the [CLAW stock-fsmp directory](https://github.com/Vhodnoylogin/claw/tree/9ed12c0d208f3480db5fd5b257233380cca16954/development/claw/src/cpp/stock-fsmp)
  and its `upstream` directory for the ownership and FSMP API headers.
  See the local Autotest `plugins/NOTICE.md` and upstream licenses.
* Use stock FSMP 4.1.1 `hdtsmp64.dll` with the SHA-256 specified by `STOCK`
  in [build.py](build.py). The builder only reads this image. It does not bundle FSMP.

From this folder, set the four paths and select one edition per build.

```powershell
$autotest = 'C:\Build\skyrim-autotest'
$toolchain = 'C:\Build\fsmp-tests.json'
$solver = 'C:\Build\stock\hdtsmp64.dll'
$out = 'C:\Build\new-morphbench-vr'
python -I -B build.py --autotest $autotest --edition vr --solver $solver --toolchain $toolchain --output $out
```

Use `--edition se` with a different fresh output directory for SE. Keep the output
outside both repositories. The build tests rotated and changed offsets, a
disabled joint, a stale Bullet cache, nonfinite data and unsupported joint types.
Only the output copy of the upstream plugin is patched. The build invokes no game.

## Use in a private test profile

Replace the previous `autotest.fsmp` manifest pin and staging entry with the
ones from `<output>/<edition>/config-fragment.json`. Preserve the rest of the
configuration, including the separately installed stock solver. Do not also enable
the public FSMP observer. Both variants use the same provider identity and DLL
name. Set FSMP sample steps to version `1.0.1`. Use the hashes from the new build.
Different build paths can change MSVC binary hashes. Run Autotest `config-check`
on the resulting configuration and scenario before a managed test through the
shared Launch Queue. See the [game tests](../../README.md).

For each bound type-12 link in `result.fsmp.constraints`, `frameOffsetA` and
`frameOffsetB` are copied at PostStep in the corresponding body frame. Rotation
is three rows acting on a column vector. Translation is in game units and already
includes any runtime scale adjustment. A null or absent frame cannot prove a limit.
`linearLimited` includes locked axes. Check the separate enabled flag.
`solverCache` preserves Bullet's stored fields. Its `calculationStep` is unknown.
Use the body transforms and the two offsets to compute the actual post-step
coordinates. This test does not recalculate live constraints or report stock
solver contact points.

## Single-step contact check

[solver_test.cpp](solver_test.cpp) is an optional standalone check for Bullet
3.25. It has no game, SDK, plugin or asset dependency. Set `$bullet` to an
installation containing `include/bullet` and `lib` for the single-precision
Windows x64 build described above. In a Visual Studio x64 developer shell
use a fresh temporary working directory for the executable and object file.
Set `$source` to the absolute path of `solver_test.cpp`.

```powershell
cl.exe /nologo /std:c++20 /EHsc /MD /O2 /DBT_USE_SSE_IN_API "/I$bullet/include/bullet" $source /link "/LIBPATH:$bullet/lib" BulletDynamics.lib BulletCollision.lib LinearMath.lib tbb12.lib
if ($LASTEXITCODE) { throw "Compile failed" }
& .\solver_test.exe
if ($LASTEXITCODE) { throw "Replay failed" }
```

Use the TBB import library only for a Bullet build linked with TBB.
The fixture contains a three-body calculation for each edition. Step 9 of
each diagnostic run provided the initial body poses, velocities and one
contact per substep. Both frame offsets came from a separate stock FSMP
session of the same edition. The comments by each example identify the
two sessions. No capture of a live game is required to repeat the calculation.

The observed RF12 centre is used only for scoring. In game units, the
position error was 0.000204 in SE and 0.001012 in VR. Removing the contact
raised those errors to 0.182 and 0.301, respectively. Keeping the contact
but turning off penetration correction gave 0.031 and 0.035.
The per-axis excess for the unmodified step was 0.767 and 0.642.
The check covers these two starting states. It cannot predict motion of an
arbitrary skinned body from an XML file alone.

The same executable also replays the right P1 joint of a WerewolfBeast
actor, SE 20261228-022147-b8c216, step 51, solver step 143. This two-body
case uses the recorded PreStep transforms and velocities with the actor at
unit scale. MorphBench supplied the node-local pivots from the skeleton,
HKX reference and XML. Conversion to the rigid body's frame subtracts the
XML centre of mass because this fixture has an identity centre basis.
An isolated 1/60 s substep uses two empty shapes, no contact manifold and
the observed spring parameters. The position error was 0.000273 game
units. The Y limit was exceeded by 0.089125 game units in this replay and
0.089264 in the game. Setting gravity to zero or dropping the centre of
mass offset raised the position error to 0.18849 or 0.32269 respectively.
See the [creature comparison](../../fixtures/creature-physics.md) for the
frame and input checks.
