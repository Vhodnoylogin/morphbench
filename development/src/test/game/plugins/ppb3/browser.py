"""Round trip the PPB editor against the same inputs as variants.py, without MO2."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("nif", "sculpt", "follow", "extended", "mirror"))
    parser.add_argument("ppb", type=Path, help="Unmodified PPB 3.0.0 data root")
    parser.add_argument("hkx", type=Path, help="Winning animation skeleton")
    parser.add_argument("expected", type=Path, help="Output root from variants.py")
    parser.add_argument("--measurements", type=Path, help="Output of evidence.py for this case")
    parser.add_argument("--assignments", type=Path, help="Winning PPB_Skeletons_Added_Race.ini")
    parser.add_argument("--pynifly", type=Path)
    parser.add_argument("--application", type=Path, default=HERE.parents[3] / "main/application")
    parser.add_argument("--chrome", type=Path, help="Chromium executable (defaults to Playwright Chromium)")
    parser.add_argument("--language", choices=("en", "ru"), default="en")
    return parser.parse_args()


def run(opts, work):
    sys.path[:0] = [str(opts.application.resolve()), str(HERE)]
    from morphbench import Config, MorphBench
    from morphbench.common import i18n
    from morphbench.common.journal import Journal
    from morphbench.gui.serve import WebServer
    from variants import BASE, EXTRA, FOLLOW, FOREARM, MIRROR, MIRROR_BASE, MIRROR_NIF, NODES, PERSONAL, SKELETON

    i18n.use(opts.language)
    cfg = Config(work / "morphbench.json")
    cfg._values.update(language=opts.language, editorTempDirectory=str(work))
    if opts.pynifly:
        cfg._values["pynifly"] = str(opts.pynifly.resolve(strict=True))
    mirror = opts.case == "mirror"
    relative = MIRROR_NIF if mirror else SKELETON
    nif = (opts.ppb / relative).resolve(strict=True)
    hkx = opts.hkx.resolve(strict=True)
    exports = [relative] if opts.case == "nif" else [Path("SKSE/Plugins/PPB_skeletons.txt")]
    if opts.case == "sculpt":
        exports.append(Path("SKSE/Plugins/PPB_tuning.txt"))
    edits = dict(nif=[FOREARM, *FOLLOW], sculpt=[FOREARM, PERSONAL], follow=FOLLOW,
                 extended=FOLLOW + EXTRA, mirror=MIRROR)[opts.case]
    inputs = [str(p.resolve(strict=True)) for p in (opts.assignments, opts.measurements) if p]
    if opts.case == "nif" and opts.measurements:
        # Reopening the NIF outside the Data tree changes its discovery root.
        plugins = opts.ppb.resolve(strict=True) / "SKSE/Plugins"
        inputs.extend(str(plugins / key) for key in ("PPB_tuning.txt", "PPB_skeletons.txt", "PPB_Settings.ini"))
        inputs.extend(str(p) for p in sorted((plugins / "PPB/Choices").glob("*.ini")))
        if not opts.assignments:
            inputs.append(str(plugins / "PPB_Skeletons_Added_Race.ini"))
    server = WebServer(MorphBench(cfg), host="127.0.0.1", port=0, journal=Journal()).start()
    try:
        request = dict(url=server.url + "?" + urlencode(dict(skeleton=nif, hkx=hkx, mode="colliders", tab="edit")),
                       browser=str(opts.chrome.resolve(strict=True)) if opts.chrome else None,
                       output=str(work), case=opts.case, exports=[p.as_posix() for p in exports],
                       nodes=dict(NODES, Foot="NPC R Foot [Lft ]") if mirror else NODES,
                       edits=edits, npc=MIRROR_BASE if mirror else BASE, inputs=inputs,
                       measurements=bool(opts.measurements))
        subprocess.run(["node", str(HERE / "browser.cjs")], cwd=work, input=json.dumps(request),
                       check=True, encoding="utf8")
        for relative in exports:
            expected = (opts.expected / opts.case / relative).read_bytes()
            if expected != (work / relative).read_bytes():
                raise ValueError(f"Different browser and Python bytes for {relative.name}")
            print(opts.case, relative.name, hashlib.sha256(expected).hexdigest())
    finally:
        server.stop()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="ppb-editor-") as folder:
        run(arguments(), Path(folder))
