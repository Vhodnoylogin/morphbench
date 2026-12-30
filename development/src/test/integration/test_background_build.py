"""Run our own short-lived process on the desktop used for background builds."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

import common
from morphbench.common.windows_process import run_hidden


DESKTOP = r"""
import ctypes as c
from ctypes import wintypes as wt
from pathlib import Path
import sys

user = c.WinDLL("user32", use_last_error=True)
user.GetThreadDesktop.restype = wt.HANDLE
user.GetUserObjectInformationW.argtypes = (wt.HANDLE, c.c_int, wt.LPVOID, wt.DWORD, wt.LPDWORD)
name = c.create_unicode_buffer(256)
desk = user.GetThreadDesktop(c.windll.kernel32.GetCurrentThreadId())
if not user.GetUserObjectInformationW(desk, 2, name, c.sizeof(name), None):
    raise c.WinError(c.get_last_error())
Path("result").write_text(name.value + "\n" + sys.argv[1], encoding="utf-8")
"""


@unittest.skipUnless(os.name == "nt", "Private desktops require Windows")
class TestBackgroundBuild(unittest.TestCase):
    def test_quoted_parameters_working_folder_and_private_desktop(self):
        with tempfile.TemporaryDirectory(prefix="MB фон ") as work:
            argument = 'Deltas "test" — вес 100\\'
            run_hidden([sys.executable, "-IB", "-c", DESKTOP, argument], cwd=work)
            name, received = (Path(work) / "result").read_text(encoding="utf-8").splitlines()
            self.assertRegex(name, "^MorphBench-[a-f0-9]{32}$")
            self.assertEqual(received, argument)

    def test_exit_timeout_and_failed_launch_are_distinct(self):
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(subprocess.CalledProcessError) as failed:
                run_hidden([sys.executable, "-IB", "-c", "raise SystemExit(19)"], cwd=work)
            self.assertEqual(failed.exception.returncode, 19)
            with self.assertRaises(subprocess.TimeoutExpired):
                run_hidden([sys.executable, "-IB", "-c", "import time; time.sleep(15)"], cwd=work, timeout=.15)
            with self.assertRaises(FileNotFoundError):
                run_hidden([str(Path(work) / "missing.exe")], cwd=work)


if __name__ == "__main__":
    common.main()
