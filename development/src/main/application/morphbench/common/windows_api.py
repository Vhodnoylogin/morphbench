"""Lazy Win32 calls shared by the launcher and background BodySlide tools."""
import ctypes
from ctypes import wintypes
import os


class WindowsAPI:
    def __init__(self):
        if os.name != "nt":
            raise OSError(os.name)
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.bind(self.kernel, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
        self.bind(self.kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)

    def bind(self, library, name, result, *arguments):
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
        setattr(self, name, function)
