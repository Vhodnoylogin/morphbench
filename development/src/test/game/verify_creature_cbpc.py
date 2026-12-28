"""Cross-check the WerewolfBeast contact profiles exported by the CLAW VR test fixture."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, nargs="?", help="Contact preflight report with paths to original files")
    parser.add_argument("layout", type=Path, nargs="?", help="Receiver layout for the same support table")
    parser.add_argument("--managed", type=Path, help="Check the dedicated VR contact control receipt")
    parser.add_argument("--browser", type=Path, help="Check mixed controls in an isolated Chromium profile")
    parser.add_argument("--application", type=Path, default=HERE.parents[1] / "main/application")
    args = parser.parse_args()
    if args.managed:
        if args.report or args.layout or args.browser:
            parser.error("Use --managed separately from the file preview")
    elif not (args.report and args.layout):
        parser.error("Supply both report and layout or use --managed")
    sys.path[:0] = [str(args.application.resolve()), str(HERE)]
    import morphbench
    if not Path(morphbench.__file__).resolve().is_relative_to(args.application.resolve()):
        parser.error("Unexpected MorphBench installation")

from engines import cbpc, cbpc_coverage, require
from verify_creatures import FIXTURES, PLUGIN, browser_check, verified_run
from verify_hands import Config, MorphBench, digest, parse_document


def selected(ranges, size):
    result = []
    for group in ranges.split(","):
        ids = list(map(int, group.split("-")))
        require(len(ids) <= 2 and 0 <= ids[0] <= ids[-1] < size, "Invalid vertex range")
        result.extend(range(ids[0], ids[-1] + 1))
    return result


def primitives(text):
    """Independent reader for the fixture's single weight, single-radius spheres and capsules."""
    name = None
    for line in text.splitlines():
        if line.startswith("["):
            name = line[1:-1]
        elif "," in line:
            ends = np.array([part.split(",") for part in line.split("&")], dtype=np.float32).astype(float)
            require(name and ends.shape in ((1, 4), (2, 4)) and np.isfinite(ends).all()
                    and ends[0, 3] == ends[-1, 3] > 0, "Unexpected contact definition")
            yield name, ends


def checked_path(file):
    path = Path(file["path"])
    require(path.stat().st_size == file["bytes"] and digest(path) == file["sha256"], "Different preflight input")
    return path


def compare(bench, row, slots, nodes, visible):
    text = checked_path(row["export"]).read_bytes().decode("ascii")
    bench.set_sliders({k: v for k, v in row["morphs"].items() if k in bench.morphs()}, replace=True)
    bench.physics_replace(parse_document("cbpc", text))
    bench.physics_weight(row["weight"])
    require(bench.physics_export("cbpc") == text, "Lossy CBPC export")
    records = [r for r in bench.physics_envelopes("cbpc")["records"] if r["type"] == "contact"]
    active = [i for i, s in enumerate(slots) if s is not None and str(i) in row["gaps"]]
    require(len(active) == len(records) == len(row["gaps"]) == row["count"] > 0, "Incomplete contacts")
    points, expected, gaps = {}, [], []
    for index, (name, ends), record in zip(active, primitives(text), records, strict=True):
        source, parts = slots[index]
        # The nose has a separate receiver on the same head bone.
        require(name == nodes["Nose" if index == 20 else source] == record["node"]
                and record["status"] == "resolved", "Unresolved or reordered primitive")
        transform = bench.rig.matrix(name).astype(float)[:3]
        scale = np.linalg.norm(transform[:, 0])
        world = ends[:, :3] @ transform[:, :3].T + transform[:, 3]
        reference = np.column_stack((world, ends[:, 3] * scale))
        require(reference.shape == np.shape(record["world_endpoints"])
                and np.allclose(reference, record["world_endpoints"], rtol=0, atol=.00005), "Different endpoints")
        expected.append((name, reference.tolist()))
        support = []
        for shape, ranges in parts.items():
            require(shape in visible, "Hidden support shape")
            if shape not in points:
                points[shape] = bench.display_vertices(shape)
            support.append(points[shape][selected(ranges, len(points[shape]))])
        geometry = [*ends[0, :3], *ends[-1, :3], ends[0, 3]]
        gap = cbpc_coverage(np.vstack(support), geometry, transform, world_scale=scale)["worldMaxGap"]
        expected_gap = row["gaps"][str(index)]
        require(gap <= .00005 and abs(gap - expected_gap) <= .00005,
                f"Different coverage for {name}/{index}, expected {expected_gap} GU, measured {gap} GU")
        gaps.append(gap)
    return dict(text=text, records=expected), max(gaps)


def last_second(ack, original, sample, previous_end):
    """Count deliveries after the driver accepted this command, excluding the approach."""
    current = ack["publication"]
    require(ack["acknowledgedByDriver"] and ack["rolesUpdated"] == 7 and not ack["errorRoles"]
            and not ack["expired"] and current["version"] == original["version"] == 2
            and current["owner"] == original["owner"] and current["command"] == original["command"] == ack["command"]
            and current["sequence"] == ack["sequence"] >= original["sequence"]
            and original["publishedTickMs"] <= current["publishedTickMs"] <= ack["acknowledgedTickMs"]
            <= ack["observedTickMs"] < current["expiresTickMs"], "Unconfirmed driver command")
    end = sample["windowEndNs"]
    start = end - 1_000_000_000
    require(previous_end < start and start >= ack["observedTickMs"] * 1_000_000 + 200_000_000,
            "Insufficient settled observation time")
    return dict(Counter(e["stringArg"] for e in sample["events"] if start < e["observedNs"] <= end))


def control(receipt):
    """Check the same held VR poses with either distribution DLL and the stock CBPC listener."""
    def fingerprint(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    run, files = verified_run(receipt, "vr")
    plan = json.loads(FIXTURES.read_bytes())["cbpc"]["control"]
    steps = json.loads((run / "scenario.json").read_bytes())["steps"]
    dll = files.pop("skse/plugins/clawdistribution.dll")
    require(fingerprint(steps) == plan["steps"] and fingerprint(files) == plan["verifiedFiles"]
            and dll in plan["distribution"].values(), "Different scene, plugins or controller targets")

    def step(i):
        return json.loads((run / f"step-{i:03}.json").read_bytes())

    geo = step(9)["result"]
    actor, epoch = geo["actor"], geo["sample"]["lifecycleEpoch"]
    nodes = {n["name"] for n in geo["geometry"]["nodes"]}
    require(actor["plugin"] == PLUGIN and actor["localId"] == 0x901 and actor["form"] == 0x0D000901
            and actor["runtimeHandle"] and epoch > 0 and len(nodes) == 27, "Unexpected receiver")
    samples = {i: step(i)["result"] for i, s in enumerate(steps) if s["args"].get("extension") == "autotest.cbpc"}
    require(all(row["actor"] == actor and row["sample"]["lifecycleEpoch"] == epoch
                for row in samples.values()), "Changed receiver or world")
    info = cbpc(list(samples.values()), actor=actor["form"], nodes=nodes)
    windows = {}
    previous = samples[8]["cbpc"]["windowEndNs"]
    for i, row in samples.items():
        if i == 8:
            continue
        ledger = step(i - 1)
        fields = ledger["returned"].split("|")
        require(ledger["called"] and "ledger=120" in fields and f"form={actor['form']}" in fields
                and "loaded=TRUE" in fields, "Receiver registration failed")
        name = steps[i]["name"]
        counts = last_second(step(i - 2), step(i - 3)["publication"], row["cbpc"], previous)
        previous = row["cbpc"]["windowEndNs"]
        target = plan["held"].get(name)
        require(target in counts if target else not counts, "Unexpected contact in " + name)
        windows[name] = counts
    return dict(run=run.name, distribution=dll, listener=info, finalSecond=windows)


def check(report, layout, browser=None):
    pins = json.loads(FIXTURES.read_bytes())["cbpc"]
    plan, mapping = (json.loads(p.read_bytes()) for p in (report, layout))
    skeleton, support = (checked_path(plan[k]) for k in ("skeleton", "support"))
    require(digest(skeleton) == mapping["skeleton"] == pins["skeleton"]
            and digest(support) == mapping["source"] == pins["support"], "Different input set")
    profiles = json.loads(support.read_bytes())["profiles"]
    require(profiles.keys() == plan["visibility"].keys() == pins["profiles"].keys(), "Different profiles")
    require(len(plan["results"]) == len(profiles) * len(pins["cases"]), "Unknown contact case")
    result = {}
    for name, spec in profiles.items():
        source = plan["visibility"][name]
        nif = Path(source["source"])
        tri = nif.with_name(nif.stem[:-2] + ".tri")
        require(digest(nif) == spec["nif"] and digest(tri) == spec["tri"], "Different mesh")
        with TemporaryDirectory() as folder:
            tmp = Path(folder)
            bench = MorphBench(Config(tmp / "settings.json"))
            bench.cfg.set("collidersFollowParts", False)
            bench.open(nif, tri, skeleton)
            bench.workspace_mode("physics")  # Compare the skinned preview with scene-space receivers.
            bench.respect_file_visibility(True)
            view = bench.file_visibility()
            require(view["complete"] and view["counts"] == source["counts"], "Different visibility")
            visible = {r["name"] for r in view["shapes"] if r["inspectionVisible"]}
            cases = [r for r in plan["results"] if r["profile"] == name]
            require([r["case"] for r in cases] == pins["cases"], "Different case selection")
            stats = result[name] = dict(regions=0, points=0)
            for row in cases:
                ref, gap = compare(bench, row, spec["slots"], mapping["nodes"], visible)
                require(len(ref["records"]) == pins["profiles"][name], "Different receiver count")
                stats["regions"] += len(ref["records"])
                stats["points"] += sum(len(ends) for _, ends in ref["records"])
                stats["maxGapGU"] = max(gap, stats.get("maxGapGU", gap))
                if browser and row["case"] == "mixed":
                    stats["browser"] = browser_check(bench, browser, tmp, {}, contacts=ref)
    return result


if __name__ == "__main__":
    result = control(args.managed) if args.managed else check(args.report, args.layout, args.browser)
    print(json.dumps(result, indent=2))
