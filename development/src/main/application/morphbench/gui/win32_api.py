"""Lazy Win32 bindings for the launcher window and folder picker."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os

from ..common.i18n import t


class _Windows:
    """Typed OS calls and structures; this object borrows its stock font/brush."""

    def __init__(self):
        if os.name != "nt":
            raise OSError(os.name)
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        self.shell = ctypes.WinDLL("shell32", use_last_error=True)
        self.LRESULT = ctypes.c_ssize_t
        self.WPARAM = ctypes.c_size_t
        self.LPARAM = ctypes.c_ssize_t
        self.WNDPROC = ctypes.WINFUNCTYPE(self.LRESULT, wintypes.HWND, wintypes.UINT,
                                         self.WPARAM, self.LPARAM)
        callback = self.WNDPROC

        class WindowClass(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT),
                        ("lpfnWndProc", callback), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                        ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
                        ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
                        ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]

        class Message(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("message", wintypes.UINT),
                        ("wParam", ctypes.c_size_t), ("lParam", ctypes.c_ssize_t),
                        ("time", wintypes.DWORD), ("pt", wintypes.POINT),
                        ("lPrivate", wintypes.DWORD)]

        self.WindowClass, self.Message = WindowClass, Message

        def bind(library, name, result, *arguments):
            function = getattr(library, name)
            function.restype, function.argtypes = result, list(arguments)
            setattr(self, name, function)

        bind(self.kernel, "GetModuleHandleW", wintypes.HMODULE, wintypes.LPCWSTR)
        bind(self.kernel, "GetCurrentProcess", wintypes.HANDLE)
        bind(self.kernel, "OpenProcess", wintypes.HANDLE,
             wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        bind(self.kernel, "GetProcessTimes", wintypes.BOOL, wintypes.HANDLE,
             ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME),
             ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME))
        bind(self.kernel, "WaitForSingleObject", wintypes.DWORD, wintypes.HANDLE, wintypes.DWORD)
        bind(self.kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
        bind(self.user, "RegisterClassExW", wintypes.WORD, ctypes.POINTER(WindowClass))
        bind(self.user, "UnregisterClassW", wintypes.BOOL, wintypes.LPCWSTR, wintypes.HINSTANCE)
        bind(self.user, "CreateWindowExW", wintypes.HWND, wintypes.DWORD,
             wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
             ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
             wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID)
        bind(self.user, "DefWindowProcW", self.LRESULT, wintypes.HWND,
             wintypes.UINT, self.WPARAM, self.LPARAM)
        bind(self.user, "GetMessageW", wintypes.BOOL, ctypes.POINTER(Message),
             wintypes.HWND, wintypes.UINT, wintypes.UINT)
        bind(self.user, "TranslateMessage", wintypes.BOOL, ctypes.POINTER(Message))
        bind(self.user, "DispatchMessageW", self.LRESULT, ctypes.POINTER(Message))
        bind(self.user, "IsDialogMessageW", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(Message))
        bind(self.user, "ShowWindow", wintypes.BOOL, wintypes.HWND, ctypes.c_int)
        bind(self.user, "UpdateWindow", wintypes.BOOL, wintypes.HWND)
        bind(self.user, "DestroyWindow", wintypes.BOOL, wintypes.HWND)
        bind(self.user, "PostQuitMessage", None, ctypes.c_int)
        bind(self.user, "PostMessageW", wintypes.BOOL, wintypes.HWND,
             wintypes.UINT, self.WPARAM, self.LPARAM)
        bind(self.user, "SendMessageW", self.LRESULT, wintypes.HWND,
             wintypes.UINT, self.WPARAM, self.LPARAM)
        bind(self.user, "SetWindowTextW", wintypes.BOOL, wintypes.HWND, wintypes.LPCWSTR)
        bind(self.user, "GetWindowTextLengthW", ctypes.c_int, wintypes.HWND)
        bind(self.user, "GetWindowTextW", ctypes.c_int, wintypes.HWND,
             wintypes.LPWSTR, ctypes.c_int)
        bind(self.user, "MoveWindow", wintypes.BOOL, wintypes.HWND,
             ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL)
        bind(self.user, "GetClientRect", wintypes.BOOL, wintypes.HWND, ctypes.POINTER(wintypes.RECT))
        bind(self.user, "EnableWindow", wintypes.BOOL, wintypes.HWND, wintypes.BOOL)
        bind(self.user, "SetTimer", ctypes.c_size_t, wintypes.HWND,
             ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID)
        bind(self.user, "KillTimer", wintypes.BOOL, wintypes.HWND, ctypes.c_size_t)
        bind(self.user, "GetSysColorBrush", wintypes.HBRUSH, ctypes.c_int)
        bind(self.user, "LoadCursorW", wintypes.HANDLE, wintypes.HINSTANCE, wintypes.LPVOID)
        bind(self.user, "DestroyIcon", wintypes.BOOL, wintypes.HICON)
        bind(self.user, "GetSystemMetrics", ctypes.c_int, ctypes.c_int)
        bind(self.gdi, "GetStockObject", wintypes.HANDLE, ctypes.c_int)
        bind(self.shell, "ExtractIconExW", wintypes.UINT, wintypes.LPCWSTR, ctypes.c_int,
             ctypes.POINTER(wintypes.HICON), ctypes.POINTER(wintypes.HICON), wintypes.UINT)
        bind(self.shell, "SetCurrentProcessExplicitAppUserModelID", ctypes.c_int32, wintypes.LPCWSTR)
        # Python is a new process: the bootstrap EXE's manifest does not set its
        # child's DPI awareness. A preconfigured host may already own this setting.
        if hasattr(self.user, "SetProcessDpiAwarenessContext"):
            bind(self.user, "SetProcessDpiAwarenessContext", wintypes.BOOL, wintypes.HANDLE)
            self.SetProcessDpiAwarenessContext(ctypes.c_void_p(-2))
        elif hasattr(self.user, "SetProcessDPIAware"):
            bind(self.user, "SetProcessDPIAware", wintypes.BOOL)
            self.SetProcessDPIAware()
        self.dpi = 96
        if hasattr(self.user, "GetDpiForSystem"):
            bind(self.user, "GetDpiForSystem", wintypes.UINT)
            self.dpi = self.GetDpiForSystem() or 96

    def process_created(self, handle):
        """The kernel's creation time for this exact handle, or None if unavailable."""
        created, exited = wintypes.FILETIME(), wintypes.FILETIME()
        kernel, user = wintypes.FILETIME(), wintypes.FILETIME()
        if not self.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                    ctypes.byref(kernel), ctypes.byref(user)):
            return None
        return (created.dwHighDateTime << 32) | created.dwLowDateTime

    def choose_folder(self, owner):
        """Show a shell picker only for an explicit Browse action; Cancel returns None.

        The shell owns the modal dialog. Its returned item list belongs to the COM
        allocator and is freed before releasing this thread's COM initialization.
        No callback is installed, so no callback lifetime crosses the modal call.
        """
        shell = ctypes.WinDLL("shell32", use_last_error=True)
        ole = ctypes.WinDLL("ole32", use_last_error=True)

        class BrowseInfo(ctypes.Structure):
            _fields_ = [("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p),
                        ("pszDisplayName", wintypes.LPWSTR), ("lpszTitle", wintypes.LPCWSTR),
                        ("ulFlags", wintypes.UINT), ("lpfn", ctypes.c_void_p),
                        ("lParam", ctypes.c_ssize_t), ("iImage", ctypes.c_int)]

        ole.CoInitializeEx.restype = ctypes.c_int32
        ole.CoInitializeEx.argtypes = [wintypes.LPVOID, wintypes.DWORD]
        ole.CoUninitialize.restype, ole.CoUninitialize.argtypes = None, []
        ole.CoTaskMemFree.restype, ole.CoTaskMemFree.argtypes = None, [ctypes.c_void_p]
        shell.SHBrowseForFolderW.restype = ctypes.c_void_p
        shell.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BrowseInfo)]
        shell.SHGetPathFromIDListEx.restype = wintypes.BOOL
        shell.SHGetPathFromIDListEx.argtypes = [ctypes.c_void_p, wintypes.LPWSTR,
                                              wintypes.DWORD, wintypes.DWORD]
        initialized = ole.CoInitializeEx(None, 0x0002)  # COINIT_APARTMENTTHREADED
        if initialized < 0:
            raise ctypes.WinError(initialized)
        item = None
        try:
            display_name = ctypes.create_unicode_buffer(260)
            info = BrowseInfo()
            info.hwndOwner = owner
            info.pszDisplayName = ctypes.cast(display_name, wintypes.LPWSTR)
            info.lpszTitle = t("launcher.browseHint")
            # File-system directories, edit field/new shell style, no New Folder action.
            info.ulFlags = 0x0001 | 0x0050 | 0x0200
            item = shell.SHBrowseForFolderW(ctypes.byref(info))
            if not item:
                return None
            path = ctypes.create_unicode_buffer(32768)
            if not shell.SHGetPathFromIDListEx(item, path, len(path), 0):
                raise ctypes.WinError(ctypes.get_last_error())
            return path.value
        finally:
            if item:
                ole.CoTaskMemFree(item)
            # Both S_OK and S_FALSE increment this thread's COM initialization count.
            ole.CoUninitialize()
