"""Optional Windows QA only. Run a supplied BodySlide 6.2.0 copy in private folders."""
import shutil
from morphbench.common.windows_process import run_hidden
from morphbench.morphs.bodyslide_library import Library
from morphbench.morphs.bodyslide_tool import stage_tool


class LocalBuild:
    def __init__(self, library, parent):
        self.work = parent / "private"
        if parent.resolve().is_relative_to(library.resolve()):
            raise ValueError("Use a temporary directory outside the supplied library")
        self.work.mkdir()
        self.bs, _ = stage_tool(Library([library]), self.work)
        for folder in ("SliderSets", "SliderGroups", "SliderPresets", "ShapeData"):
            shutil.copytree(library / folder, self.bs / folder)

    def install(self, directory):
        for file in directory.rglob("*"):
            if file.is_file():
                target = self.bs / file.relative_to(directory)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(file.read_bytes())

    @staticmethod
    def zero(family):
        return "HIMBO Zero for OBody" if family == "himbo" else "- Zeroed Sliders -"

    def build(self, group, preset, dest):
        dest = dest.resolve()
        dest.mkdir()
        run_hidden([str(self.bs / "BodySlide.exe"), "--quiet", "--groupbuild", group,
                    "--preset", preset, "--trimorphs", "--targetdir", str(dest)], cwd=self.bs)
        [low] = dest.rglob("*_0.nif")
        [high] = dest.rglob("*_1.nif")
        [tri] = dest.rglob("*.tri")
        if not low.parent == high.parent == tri.parent:
            raise ValueError("Unexpected BodySlide outputs")
        return [low, high]
