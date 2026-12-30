"""Replay the 0.14.0 public surface without opening a browser or starting a game."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from unittest.mock import patch
from urllib.request import Request

HERE = Path(__file__).resolve().parent
APP = HERE.parents[1] / "main/application"
LIB = APP / "morphbench"
sys.path.insert(0, str(HERE.parent / "integration"))
os.environ["MORPHBENCH_LANG"] = "en"
from test_serve import TestWebServer, get
from test_contract import PAYLOAD, mb
from morphbench.config import Config, DEFAULTS
from morphbench.workspace import WORKSPACE_TABS, WORKSPACE_ENABLED_MODES, _WORKSPACE_ACTIONS
from morphbench.gui.http_handler import _LAUNCHER_ROUTES


def cli_case(name, option, code):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            status = mb.main([name, option])
        except SystemExit as exc:
            status = exc.code
    if status != code or bool(out.getvalue()) != (code == 0) or bool(err.getvalue()) != (code != 0):
        raise AssertionError((name, option, status, err.getvalue()))
    return out.getvalue() or err.getvalue()


def cli():
    results = {}
    for entry in mb.offered():
        help_text = cli_case(entry.name, "--help", 0)
        refusal = cli_case(entry.name, "--mb-invalid-option", 2)
        results[entry.name] = {
            "options": sorted(set(re.findall(r"--[a-z][-a-z0-9]*", help_text))),
            "error": refusal.splitlines()[-1],
            "keys": sorted(PAYLOAD.get(entry.name, [])),
        }
    return results


def http():
    source = (LIB / "gui/http_handler.py").read_text(encoding="utf-8")
    before, after = source.split("    def do_POST(")
    reads = set(re.findall(r'elif path == "(/api/[^"]+)"', before)) | set(_LAUNCHER_ROUTES)
    writes = sorted(set(re.findall(r'"(/api/[^"]+)":', after)))
    results = {}
    server = TestWebServer
    try:
        server.setUpClass()

        def request(path, method, expected, foreign=False):
            headers = {"Origin": "http://example.invalid"} if foreign else {}
            code, mime, raw = get(Request(server.base + path, method=method, headers=headers))
            if code != expected:
                raise AssertionError((path, method, expected, code, raw[:160]))
            body = json.loads(raw) if "application/json" in mime else None
            if code >= 400 and not isinstance(body.get("error"), str):
                raise AssertionError(path)
            key = method + " " + path + (" foreign" if foreign else "")
            results[key] = [code, mime, sorted(body) if isinstance(body, dict) else type(body).__name__]

        for path in sorted(reads):
            request(path, "GET", 403, True)
        for path in writes:
            request(path, "POST", 403, True)
        for path in ("/", "/api/environment", "/api/launcher/v1/environment", "/api/root",
                     "/api/launcher/v1/root", "/api/catalog", "/api/payload?index=0",
                     "/api/workspace", "/api/addons", "/api/preview-payload?index=0"):
            request(path, "GET", 200)
        for path, status in (("/api/payload?index=bad", 400), ("/api/payload?index=99", 404),
                             ("/api/launcher/v1/shutdown?pid=0", 409), ("/api/unknown", 404)):
            request(path, "GET", status)
        request("/api/shutdown", "GET", 200)
    finally:
        server.doClassCleanups()
    return results


def navigation(bench):
    states = {}
    for mode, tabs in WORKSPACE_TABS.items():
        bench.workspace_mode(mode)
        for tab in tabs:
            state = bench.workspace_tab(tab)
            if state["mode"] != mode or state["tab"] != tab:
                raise AssertionError(state)
            try:
                bench.workspace_tab("no-such-tab")
            except ValueError as exc:
                if state != bench.workspace_state():
                    raise AssertionError("Failed navigation mutated the workspace")
                states[mode + "/" + tab] = str(exc)
            else:
                raise AssertionError("Invalid tab accepted")
    return states


def settings(folder):
    path = Path(folder) / "settings.json"
    for key, value in DEFAULTS.items():
        others = dict(DEFAULTS)
        del others[key]
        others["future-setting"] = "preserve"
        path.write_text(json.dumps(others), encoding="utf-8")
        cfg = Config(path)
        saved = json.loads(path.read_text(encoding="utf-8"))
        if cfg[key] != value or key not in saved or saved["future-setting"] != "preserve":
            raise AssertionError(key)
    broken = b'{"incomplete":'
    path.write_bytes(broken)
    fallback = Config(path)
    if not fallback.notes or path.read_bytes() != broken or any(fallback[k] != v for k,v in DEFAULTS.items()):
        raise AssertionError("Invalid settings changed or lost fallback values")


def inventory():
    scripts = [(LIB / "plugins" / name).read_text(encoding="utf-8")
               for name in ("addons.js", "addon_preview_host.js")]
    methods = sorted(set(re.findall(r'case "([a-zA-Z]+[.][.a-zA-Z]+)"', "\n".join(scripts))))
    sdk = (APP / "web/addon-sdk.js").read_text(encoding="utf-8")
    shortcuts = sorted(set(re.findall(r'(?:request|call)\("([.a-zA-Z]+)"', sdk)))
    if not set(shortcuts) <= set(methods):
        raise AssertionError(set(shortcuts) - set(methods))
    with tempfile.TemporaryDirectory() as folder:
        from test_serve import common
        settings(folder)
        config = common.config(folder)
        with patch.object(mb, "Config", return_value=config):
            commands = cli()
            tabs = navigation(mb.MorphBench(config))
    subprocess.run(["node", HERE / "sdk_transport.cjs", APP / "web/addon-sdk.js"],
                   input=json.dumps(methods), text=True, timeout=20, check=True)
    return {"cli": commands, "http": http(), "sdk": methods, "shortcuts": shortcuts,
            "settings": DEFAULTS, "tabs": WORKSPACE_TABS, "available": WORKSPACE_ENABLED_MODES,
            "actions": _WORKSPACE_ACTIONS, "invalidTabs": tabs}


if __name__ == "__main__":
    actual = json.loads(json.dumps(inventory(), allow_nan=False))
    baseline = json.loads((HERE / "surface-014.json").read_text(encoding="utf-8"))
    if actual != baseline:
        raise SystemExit("Surface changed: " + ", ".join(k for k in baseline if actual.get(k) != baseline[k]))
    print({key: len(items) for key, items in actual.items()})
