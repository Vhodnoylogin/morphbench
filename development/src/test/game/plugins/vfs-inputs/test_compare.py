"""Offline controls for the file comparison. No MO2, game assets or native DLL required."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest

from client import PATHS, read
from compare import compare


class VfsTests(unittest.TestCase):
    def setUp(self):
        rows, observed, pins = [], [], []
        for i, path in enumerate(PATHS):
            sha = hashlib.sha256(path.as_posix().encode()).hexdigest()
            blob = dict(status="ok", bytes=len(path.as_posix()), sha256=sha)
            row = dict(path=str(path), loose=dict(blob, identity=[1, 2, i]))
            if path.suffix in (".nif", ".hkx"):
                row["resource"] = blob
            rows.append(row)
            observed.append(dict(path=path.as_posix(), **blob))
            pins.append(dict(path=path.as_posix(), sha256=sha))
        first = dict(provider="morphbench_vfs", providerVersion="1.0.0", ok=True, available=True,
                     readOnly=True, playerCell=7, gamePid=42, lifecycleEpoch=2, files=rows,
                     process=dict(pid=42, identityAvailable=True, createdFileTime100ns=98),
                     sample=dict(lifecycleEpoch=2, sequence=1, producerMonotonicNs=203))
        last = copy.deepcopy(first)
        last["sample"].update(sequence=2, producerMonotonicNs=450)
        self.args = first, last, dict(files=observed), pins

    def test_read_bytes_and_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "asset.nif"
            self.assertTrue(read(file)["missing"])
            file.write_bytes(b"\x00\r\n\xff")
            self.assertEqual(read(file)["sha256"], hashlib.sha256(file.read_bytes()).hexdigest())
            file.write_bytes(b"")
            with self.assertRaises(ValueError):
                read(file)

    def test_paths_are_case_insensitive_and_order_independent(self):
        client = self.args[2]["files"]
        client.reverse()
        client[0]["path"] = client[0]["path"].upper().replace("/", "\\")
        result = compare(*self.args)
        self.assertEqual(sum(r["loose"] for r in result), 13)
        self.assertEqual(sum(r["engineStream"] for r in result), 6)

    def test_distinguish_archives_from_missing_settings_and_denied_reads(self):
        first, last, app, pins = self.args
        file = pins.pop()
        member = pins.pop(5)
        member["bytes"] = app["files"][5]["bytes"]
        for i in (5, 12):
            for sample in (first, last):
                sample["files"][i]["loose"] = dict(status="open_failed", win32=3)
            app["files"][i] = dict(path=str(PATHS[i]), status="open_failed", missing=True, errno=2)
        args = *self.args, [member], [file["path"]]
        result = compare(*args)
        self.assertTrue(result[5]["engineStream"])
        self.assertFalse(result[5]["loose"])
        self.assertEqual(result[12]["status"], "absent")
        app["files"][5]["win32"] = 5
        with self.assertRaises(ValueError):
            compare(*args)

    def test_reject_changed_bytes_process_file_or_time(self):
        for change in (
            lambda a, b, c, p: c["files"][1].update(sha256="0" * 64),
            lambda a, b, c, p: b["process"].update(createdFileTime100ns=99),
            lambda a, b, c, p: b["sample"].update(producerMonotonicNs=203),
            lambda a, b, c, p: b["files"][2]["loose"].update(identity=[1, 2, 9]),
            lambda a, b, c, p: c["files"].append(c["files"][0]),
            lambda a, b, c, p: p.pop(),
            lambda a, b, c, p: [s["files"][0]["resource"].update(sha256="1" * 64) for s in (a, b)],
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                args = copy.deepcopy(self.args)
                change(*args)
                compare(*args)
