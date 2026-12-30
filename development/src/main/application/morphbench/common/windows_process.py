"""Run BodySlide on a non-interactive Windows desktop. Never switch the input desktop."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as wt
import os
import subprocess
from uuid import uuid4


class _Startup(c.Structure):
    _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR),
                ("lpTitle", wt.LPWSTR), ("dwX", wt.DWORD), ("dwY", wt.DWORD),
                ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD), ("dwXCountChars", wt.DWORD),
                ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD), ("dwFlags", wt.DWORD),
                ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD), ("lpReserved2", c.c_void_p),
                ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE)]


class _Process(c.Structure):
    _fields_ = [("process", wt.HANDLE), ("thread", wt.HANDLE), ("pid", wt.DWORD), ("tid", wt.DWORD)]


def _function(lib, name, result, *arguments):
    fn = getattr(lib, name)
    fn.argtypes, fn.restype = arguments, result
    return fn


def run_hidden(args, *, cwd, timeout=90):
    if os.name != "nt":
        raise OSError(os.name)
    user = c.WinDLL("user32", use_last_error=True)
    kernel = c.WinDLL("kernel32", use_last_error=True)
    desktop = _function(user, "CreateDesktopW", wt.HANDLE, wt.LPCWSTR, wt.LPCWSTR, c.c_void_p,
                        wt.DWORD, wt.DWORD, c.c_void_p)
    close_desktop = _function(user, "CloseDesktop", wt.BOOL, wt.HANDLE)
    create = _function(kernel, "CreateProcessW", wt.BOOL, wt.LPCWSTR, wt.LPWSTR, c.c_void_p,
                       c.c_void_p, wt.BOOL, wt.DWORD, c.c_void_p, wt.LPCWSTR,
                       c.POINTER(_Startup), c.POINTER(_Process))
    wait = _function(kernel, "WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
    terminate = _function(kernel, "TerminateProcess", wt.BOOL, wt.HANDLE, wt.UINT)
    code = _function(kernel, "GetExitCodeProcess", wt.BOOL, wt.HANDLE, c.POINTER(wt.DWORD))
    close = _function(kernel, "CloseHandle", wt.BOOL, wt.HANDLE)
    cmd = c.create_unicode_buffer(subprocess.list2cmdline(args))
    name = "MorphBench-" + uuid4().hex
    info = _Startup(cb=c.sizeof(_Startup), lpDesktop=name, dwFlags=1, wShowWindow=0)
    process = _Process()
    # READOBJECTS | CREATEWINDOW | CREATEMENU | ENUMERATE | WRITEOBJECTS
    handle = desktop(name, None, None, 0, 0xC7, None)
    if not handle:
        raise c.WinError(c.get_last_error())
    try:
        if not create(str(args[0]), cmd, None, None, False, 0x08000000, None, str(cwd),
                      c.byref(info), c.byref(process)):
            raise c.WinError(c.get_last_error())
        try:
            result = wait(process.process, int(timeout * 1000))
            if result == 258:
                raise subprocess.TimeoutExpired(args, timeout)
            exit_code = wt.DWORD()
            if result or not code(process.process, c.byref(exit_code)):
                raise c.WinError(c.get_last_error())
            if exit_code.value:
                raise subprocess.CalledProcessError(exit_code.value, args)
        finally:
            # Covers user interruption during a command-line build as well.
            if wait(process.process, 0) == 258 and terminate(process.process, 1):
                wait(process.process, 5000)
            close(process.thread)
            close(process.process)
    finally:
        close_desktop(handle)
