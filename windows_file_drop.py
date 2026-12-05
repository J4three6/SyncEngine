"""Receive Explorer file drops on a Windows Tk toplevel."""
import ctypes
from ctypes import wintypes
import sys


class WindowsFileDrop:
    def __init__(self, window, receive, report_error):
        if sys.platform != 'win32':
            raise RuntimeError('Windows file dropping is unavailable on this platform')

        user32 = ctypes.WinDLL('user32', use_last_error=True)
        shell32 = ctypes.WinDLL('shell32', use_last_error=True)
        controls = ctypes.WinDLL('comctl32', use_last_error=True)
        hwnd_t, uint_t = wintypes.HWND, wintypes.UINT
        uint_ptr, int_ptr = ctypes.c_size_t, ctypes.c_ssize_t
        subclass_t = ctypes.WINFUNCTYPE(int_ptr, hwnd_t, uint_t, uint_ptr, int_ptr, uint_ptr, uint_ptr)

        user32.GetAncestor.argtypes = (hwnd_t, uint_t)
        user32.GetAncestor.restype = hwnd_t
        controls.SetWindowSubclass.argtypes = (hwnd_t, subclass_t, uint_ptr, uint_ptr)
        controls.SetWindowSubclass.restype = wintypes.BOOL
        controls.RemoveWindowSubclass.argtypes = (hwnd_t, subclass_t, uint_ptr)
        controls.RemoveWindowSubclass.restype = wintypes.BOOL
        controls.DefSubclassProc.argtypes = (hwnd_t, uint_t, uint_ptr, int_ptr)
        controls.DefSubclassProc.restype = int_ptr
        shell32.DragAcceptFiles.argtypes = (hwnd_t, wintypes.BOOL)
        shell32.DragAcceptFiles.restype = None
        shell32.DragQueryFileW.argtypes = (wintypes.HANDLE, uint_t, wintypes.LPWSTR, uint_t)
        shell32.DragQueryFileW.restype = uint_t
        shell32.DragFinish.argtypes = (wintypes.HANDLE,)
        shell32.DragFinish.restype = None
        query = shell32.DragQueryFileW

        @subclass_t
        def dispatch(hwnd, message, wparam, lparam, subclass_id, _):
            if message == 0x0233:  # WM_DROPFILES
                try:
                    paths = []
                    for index in range(query(wparam, 0xFFFFFFFF, None, 0)):
                        buffer = ctypes.create_unicode_buffer(query(wparam, index, None, 0) + 1)
                        if query(wparam, index, buffer, len(buffer)):
                            paths.append(buffer.value)
                    receive(paths)
                except Exception as exc:
                    report_error(str(exc))
                finally:
                    shell32.DragFinish(wparam)
                return 0
            if message == 0x0082:  # WM_NCDESTROY
                controls.RemoveWindowSubclass(hwnd, dispatch, subclass_id)
            return controls.DefSubclassProc(hwnd, message, wparam, lparam)

        # Tk returns its inner HWND. Explorer targets the top-level wrapper.
        self.hwnd = user32.GetAncestor(window.winfo_id(), 2)
        self.dispatch = dispatch
        if not self.hwnd or not controls.SetWindowSubclass(self.hwnd, dispatch, 1, 0):
            raise RuntimeError('Could not register the Sync Engine window for file drops')
        shell32.DragAcceptFiles(self.hwnd, True)
