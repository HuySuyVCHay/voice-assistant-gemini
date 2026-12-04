"""Глобальная горячая клавиша Ctrl+Alt+P: работает, даже когда окно ПИПКИ свёрнуто.

Windows: системная функция RegisterHotKey в отдельном потоке.
На Mac глобальные клавиши требуют разрешения «Универсальный доступ», поэтому пока выключены."""

import ctypes
import threading

from pipka.system import IS_WINDOWS

if IS_WINDOWS:
    import ctypes.wintypes

HOTKEY_TEXT = "Ctrl+Alt+P"
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
VK_P = 0x50
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
HOTKEY_ID = 0x5150


class GlobalHotkey:
    def __init__(self, on_press, on_error=None):
        self.on_press = on_press
        self.on_error = on_error or (lambda message: None)
        self._thread = None
        self._thread_id = None

    @property
    def supported(self):
        return IS_WINDOWS

    def start(self):
        if not IS_WINDOWS or self._thread is not None:
            return False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        if self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    def _loop(self):
        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        if not user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_P):
            self.on_error(f"Горячая клавиша {HOTKEY_TEXT} занята другой программой.")
            return
        try:
            message = ctypes.wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == WM_HOTKEY and message.wParam == HOTKEY_ID:
                    self.on_press()
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)
