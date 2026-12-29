"""Validate and extract portable PPB observations from a closed Autotest run."""

import argparse
import hashlib
import json
from pathlib import Path


def require(condition, why):
    if not condition:
        raise ValueError(why)


def read(path):
    return path.read_text(encoding="utf-8-sig")


def check(directory, launched):
    state = json.loads(read(directory / "state.json"))
    require(directory.name == Path(launched["run"]).name and state["rootBuilder"]["runId"] == directory.name,
            "Wrong run")
    require(launched["launchNoticeClosed"] and state["done"] and launched["restored"] and
            state["restored"] and state["restoreErrors"] == [] and
            state["saveCustody"]["status"] == "unchanged" and state["rootBuilder"]["phase"] == "restored",
            "Session was not fully restored")
    require(launched["result"] == state["result"] == "passed", "Scenario failed")
    pins = None
    exit_ok = False
    for line in read(directory / "steps.jsonl").splitlines():
        event = json.loads(line)
        if event["kind"] == "skse-predispatch-vfs-verified":
            require(pins is None and event["runId"] == directory.name, "Unexpected VFS receipt")
            files = event["observation"]["files"]
            lookup = {x["path"]: x for x in files}
            pins = {}
            require(len(lookup) == len(files) == len(event["entries"]), "Incomplete VFS receipt")
            for entry in event["entries"]:
                path = entry["path"]
                got = lookup[path]
                if entry.get("absent"):
                    require(got["status"] == "not-found", path)
                else:
                    require(got["status"] == "verified" and got["sha256"] == entry["sha256"] and
                            got["real"].casefold() == entry["real"].casefold(), path)
                    pins[path] = got["sha256"]
        if event["kind"] == "game-termination-summary":
            term = event["termination"]
            exit_ok = term["kind"] == "normal_close" and term["exitCode"] == 0
    require(pins and exit_ok, "Missing verified VFS or clean exit")
    return pins


def extract(result):
    launched = json.loads(read(result))
    directory = Path(launched["run"])
    pins = check(directory, launched)
    scenario = directory / "scenario.json"
    selected = []
    for i, step in enumerate(json.loads(read(scenario))["steps"]):
        if step.get("args", {}).get("extension") != "morphbench.ppb":
            continue
        response = json.loads(read(directory / f"step-{i:03d}.json"))
        data = response["result"]
        require(data["actor"]["form"] == step["args"]["request"]["targetFormId"], "Wrong actor")
        sample = data["sample"]
        selected.append(dict(step=i, phase=step["name"],
                             sequence=sample["sequence"], epoch=sample["lifecycleEpoch"],
                             **{k: data[k] for k in (
                                 "actor", "base", "build", "producerFrame", "window",
                                 "driven", "ready", "skeleton", "unitsPerMetre", "nodes", "capsules")},
                             animation=data.get("animation"), drive=data.get("drive"),
                             race=data.get("race"), basePlugin=data.get("basePlugin"), baseLocalId=data.get("baseLocalId")))
    require(selected, "No PPB samples")
    return dict(schema=1, run=directory.name, pins=pins, observations=selected,
                scenarioSha256=hashlib.sha256(scenario.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="JSON stdout from one managed run")
    parser.add_argument("destination", type=Path)
    options = parser.parse_args()
    extracted = extract(options.result)
    with options.destination.open("x", encoding="utf-8") as out:
        json.dump(extracted, out, allow_nan=False)
