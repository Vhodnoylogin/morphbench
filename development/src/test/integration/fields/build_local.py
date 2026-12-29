"""Optional Windows QA only. Run a supplied BodySlide 6.2.0 copy in private folders."""
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree as ET


class LocalBuild:
    def __init__(self, library, parent):
        self.work = parent / "private"
        self.bs = self.work / "CalienteTools/BodySlide"
        if parent.resolve().is_relative_to(library.resolve()):
            raise ValueError("Use a temporary directory outside the supplied library")
        shutil.copytree(library, self.bs, ignore=shutil.ignore_patterns("Log_BS.txt"))
        exe = self.bs / "BodySlide.exe"
        if sha256(exe.read_bytes()).hexdigest() != "356a6b79de9efe5ecbf5cad136193dd1f29ef21e5b7976f7981c889139445a3a":
            raise ValueError("This check uses the BodySlide 6.2.0 reference binary")
        data, outputs = self.work / "data", self.work / "output"
        data.mkdir()
        outputs.mkdir()
        tree = ET.parse(self.bs / "Config.xml")
        for key, value in {"GameDataPath": data, "OutputDataPath": outputs, "ProjectPath": self.bs,
                           "GameDataPaths/SkyrimSpecialEdition": data, "TargetGame": 4,
                           "WarnMissingGamePath": "false", "BSATextureScan": "false", "Language": 0}.items():
            tree.find(key).text = str(value) + ("\\" if isinstance(value, Path) else "")
        tree.write(self.bs / "Config.xml", encoding="utf-8", xml_declaration=True)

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
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = subprocess.SW_HIDE
        subprocess.run([str(self.bs / "BodySlide.exe"), "--quiet", "--groupbuild", group,
                        "--preset", preset, "--trimorphs", "--targetdir", str(dest)], cwd=self.bs,
                       stdin=subprocess.DEVNULL, startupinfo=startup, timeout=90, check=True)
        [low] = dest.rglob("*_0.nif")
        [high] = dest.rglob("*_1.nif")
        [tri] = dest.rglob("*.tri")
        if not low.parent == high.parent == tri.parent:
            raise ValueError("Unexpected BodySlide outputs")
        return [low, high]
