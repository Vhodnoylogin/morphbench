# Install MorphBench for Windows

Download the x64 `.7z` from [Releases](https://github.com/Vhodnoylogin/morphbench/releases/latest).
Extract `root/Morphbench` into a writable tools directory outside `Data`.
For a manual install you can move the entire `Morphbench` folder. Run these commands
from that folder with a 64-bit CPython 3.12–3.15 installation.

```powershell
python -c "import sys; print(sys.executable)"
python app/mb.py
```

The second command opens a local browser tab. If the selected Python needs
NumPy or Pillow, run `python -m pip install --target packages -r requirements.txt`
once, then start again. Use a fresh directory for `packages` after changing Python
minor versions. The 7z supplies PyNifly and NiflyDLL. Blender is optional.

## Mod Organizer 2

1. Add an executable in MO2. Set **Binary** to the absolute path printed by the first command.
2. Set **Start in** to your `Morphbench` folder, for example `D:\Tools\Morphbench`.
3. Set **Arguments** to `"D:\Tools\Morphbench\app\mb.py" serve`, adjusting the path.
4. Stop any previous server, select your profile and run the entry through MO2.
   Check the reported data root and browse for a file supplied by that profile.
   To inspect detection from the console, replace `serve` with `env --json` in that entry.

An external installation can see the profile through MO2 without Root Builder.
For deployments via [Root Builder](https://www.nexusmods.com/skyrimspecialedition/mods/31720),
keep the archive's `root/Morphbench` layout. Point the arguments and working directory
at the deployed paths. Sync settings and plugins back to the permanent mod before clearing a deployment.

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

## Compatibility with Launcher v3

If you already use Launcher v3, keep the same EXE and install the [Application update](updating.md).
For a fresh v3 installation, extract the original Launcher v3 ZIP and then the Application ZIP
into the same location. With separate Root Builder mods, enable both and give Application
higher priority. Start `launcher\morphbench.exe` or use
`.\launcher\python\python.exe .\launcher\mb.py serve`. This option supplies its own Python
and NIF reader. Keep the v3 files together.

In the 7z the `launcher` folder only contains the legacy entry script and its translations.
The installed-Python command uses `app/mb.py` directly. Browser plugins live in `plugins`,
settings in `app/morphbench.json`. See [updates and migration](updating.md) before
upgrading from Launcher v1/v2 or an older flat installation.

## Python API

Use the same Python as the application. The CLI adds the private packages directory automatically.
For an external script add it to the process search path before the first import. Adjust `home` to your installation.

```python
from pathlib import Path
import sys

home = Path(r"D:\Tools\Morphbench")
sys.path[:0] = [str(home / "app"), str(home / "packages")]
from morphbench import MorphBench

bench = MorphBench()
```
