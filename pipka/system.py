"""Всё, что на Windows и Mac делается по-разному: открыть файл, звук, папка данных, шрифт.
Остальной код зовёт эти функции и не думает, на какой он системе."""

import ctypes
import os
import re
import subprocess
import sys
import time
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

FONT = "Segoe UI" if IS_WINDOWS else ("Helvetica Neue" if IS_MAC else "Sans Serif")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

try:
    import winsound
except ImportError:
    winsound = None


def data_dir():
    """Папка с данными готового приложения (память, ключи, настройки)."""
    if IS_WINDOWS:
        return Path(os.environ.get("APPDATA") or Path.home()) / "PIPKA"
    if IS_MAC:
        return Path.home() / "Library" / "Application Support" / "PIPKA"
    return Path.home() / ".pipka"


def open_path(target):
    """Открывает файл, папку, программу или ссылку так, как это сделал бы двойной клик."""
    target = str(target)
    if IS_WINDOWS:
        os.startfile(target)
    elif IS_MAC:
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def reveal(path):
    """Показывает файл выделенным в папке (Проводник / Finder)."""
    if IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", str(path)])
    elif IS_MAC:
        subprocess.Popen(["open", "-R", str(path)])
    else:
        open_path(Path(path).parent)


MAC_SOUNDS = {"low": "Tink", "mid": "Glass", "high": "Hero"}


def beep(freq=880, ms=120):
    """Короткий звуковой сигнал. На Mac — системный звук, ближайший по высоте."""
    if winsound is not None:
        try:
            winsound.Beep(int(freq), int(ms))
        except RuntimeError:
            pass
        return
    if IS_MAC:
        name = MAC_SOUNDS["low" if freq < 900 else ("mid" if freq < 1300 else "high")]
        try:
            subprocess.Popen(["afplay", f"/System/Library/Sounds/{name}.aiff"])
        except OSError:
            pass


def osascript(script, timeout=10):
    """Выполняет AppleScript на Mac. Возвращает (успех, вывод)."""
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True,
                                timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return result.returncode == 0, (result.stdout or result.stderr).strip()


def uptime_seconds():
    """Сколько секунд компьютер включён. None, если узнать не получилось."""
    try:
        if IS_WINDOWS:
            ticks = ctypes.windll.kernel32.GetTickCount64
            ticks.restype = ctypes.c_uint64
            return ticks() // 1000
        if IS_MAC:
            out = subprocess.run(["sysctl", "-n", "kern.boottime"], capture_output=True,
                                 text=True, timeout=5).stdout
            boot = re.search(r"sec\s*=\s*(\d+)", out)
            return int(time.time()) - int(boot.group(1)) if boot else None
        with open("/proc/uptime", encoding="utf-8") as file:
            return int(float(file.read().split()[0]))
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None
