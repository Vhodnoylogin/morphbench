"""Run BodySlide on a non-interactive Windows desktop. Never switch the input desktop."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as wt
import subprocess
from uuid import uuid4

from .startup_info import StartupInfo
from .windows_api import WindowsAPI


class _Process(c.Structure):
    _fields_ = [("process", wt.HANDLE), ("thread", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


def run_hidden(args, *, cwd, timeout=90):
    api = WindowsAPI()
    api.bind(api.user, "CreateDesktopW", wt.HANDLE, wt.LPCWSTR, wt.LPCWSTR, c.c_void_p,
             wt.DWORD, wt.DWORD, c.c_void_p)
    api.bind(api.user, "CloseDesktop", wt.BOOL, wt.HANDLE)
    api.bind(api.kernel, "CreateProcessW", wt.BOOL, wt.LPCWSTR, wt.LPWSTR, c.c_void_p,
             c.c_void_p, wt.BOOL, wt.DWORD, c.c_void_p, wt.LPCWSTR, c.POINTER(StartupInfo), c.POINTER(_Process))
    api.bind(api.kernel, "TerminateProcess", wt.BOOL, wt.HANDLE, wt.UINT)
    api.bind(api.kernel, "GetExitCodeProcess", wt.BOOL, wt.HANDLE, c.POINTER(wt.DWORD))
    cmd = c.create_unicode_buffer(subprocess.list2cmdline(args))
    name = "MorphBench-" + uuid4().hex
    info = StartupInfo(name)
    process = _Process()
    # READOBJECTS | CREATEWINDOW | CREATEMENU | ENUMERATE | WRITEOBJECTS
    handle = api.CreateDesktopW(name, None, None, 0, 0xC7, None)
    if not handle:
        raise c.WinError(c.get_last_error())
    try:
        if not api.CreateProcessW(str(args[0]), cmd, None, None, False, 0x08000000, None, str(cwd),
                                  c.byref(info), c.byref(process)):
            raise c.WinError(c.get_last_error())
        try:
            result = api.WaitForSingleObject(process.process, int(timeout * 1000))
            if result == 258:
                raise subprocess.TimeoutExpired(args, timeout)
            exit_code = wt.DWORD()
            if result or not api.GetExitCodeProcess(process.process, c.byref(exit_code)):
                raise c.WinError(c.get_last_error())
            if exit_code.value:
                raise subprocess.CalledProcessError(exit_code.value, args)
        finally:
            # Covers user interruption during a command-line build as well.
            if api.WaitForSingleObject(process.process, 0) == 258 and api.TerminateProcess(process.process, 1):
                api.WaitForSingleObject(process.process, 5000)
            api.CloseHandle(process.thread)
            api.CloseHandle(process.process)
    finally:
        api.CloseDesktop(handle)
