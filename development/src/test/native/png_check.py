"""Decode real native exports independently and exercise projection, morphs and write protection."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageChops

exe, mo = map(Path, sys.argv[1:])
for mod, stem, morph in [
    ("NeverNude", "malebody", "ArmsFore"),
    ("NeverNude", "femalebody", "ForearmSize"),
    ("CLAW NeverNude HIMBO and 3BA", "femalebody", "ForearmSize"),
]:
    root = mo / f"mo2 se test/mods/BodySlide Output - {mod}/meshes/actors/character/character assets"
    with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
        cfg, out = Path(tmp)/"options.json", Path(tmp)/"test.png"
        cmd = [exe, "png", root/f"{stem}_1.nif", "--tri", root/f"{stem}.tri",
               "--options", cfg, "--out", out]

        def render(**opts):
            cfg.write_text(json.dumps(dict(width=640, height=800, **opts)))
            subprocess.run(cmd, check=True)
            with Image.open(out) as im:
                assert im.size == (640, 800) and im.format == "PNG"
                image = im.convert("RGB")
            out.unlink()
            return image

        base = render()
        assert base.tobytes() == render(morphs={morph: 0}).tobytes()
        changed = ImageChops.difference(base, render(morphs={morph: 1})).getbbox()
        assert changed and changed[3]-changed[1] < 400, changed
        assert ImageChops.difference(base, render(yaw=90, pitch=15)).getbbox()
        for invalid in ({"width": -1}, {"height": 4097}, {"morphs": {"typo": 1}}):
            cfg.write_text(json.dumps(invalid))
            assert subprocess.run(cmd, capture_output=True).returncode and not out.exists()
        cfg.write_text("{}")
        out.write_bytes(b"original")
        assert subprocess.run(cmd, capture_output=True).returncode and out.read_bytes() == b"original"
        print(mod, stem, changed)
