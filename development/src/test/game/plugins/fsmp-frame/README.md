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
