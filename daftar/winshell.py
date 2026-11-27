"""Small Windows integrations that need no admin rights and no signing.

- "Sort with Daftar" in File Explorer's right-click menu. Uses the classic
  menu registration under HKEY_CURRENT_USER: it shows directly on Windows 10
  and under "Show more options" on Windows 11. (The new Windows 11 top-level
  menu needs a signed package; that comes later.)
- Start with Windows, quietly in the system tray.
"""

import os
import subprocess
import sys

MENU_KEYS = [
    r"Software\Classes\Directory\shell\Daftar",              # right-click a folder
    r"Software\Classes\Directory\Background\shell\Daftar",   # right-click inside one
]
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def is_windows():
    return sys.platform == "win32"


def app_command():
    """How to launch this app again: the .exe, or python -m daftar."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    return f'"{pyw}" -m daftar'


def set_context_menu(on: bool):
    if not is_windows():
        return False
    import winreg
    targets = ["%1", "%V"]
    for key, arg in zip(MENU_KEYS, targets):
        if on:
            k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, key)
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "Sort with Daftar")
            icon = sys.executable if getattr(sys, "frozen", False) else ""
            if icon:
                winreg.SetValueEx(k, "Icon", 0, winreg.REG_SZ, icon)
            c = winreg.CreateKey(k, "command")
            winreg.SetValueEx(c, "", 0, winreg.REG_SZ, f'{app_command()} --scan "{arg}"')
        else:
            for sub in (key + r"\command", key):
                try:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
                except OSError:
                    pass
    return True


def context_menu_installed():
    if not is_windows():
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, MENU_KEYS[0]))
        return True
    except OSError:
        return False


def set_start_with_windows(on: bool):
    if not is_windows():
        return False
    import winreg
    k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
    if on:
        winreg.SetValueEx(k, "Daftar", 0, winreg.REG_SZ, f"{app_command()} --background")
    else:
        try:
            winreg.DeleteValue(k, "Daftar")
        except OSError:
            pass
    return True


def starts_with_windows():
    if not is_windows():
        return False
    import winreg
    try:
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY)
        winreg.QueryValueEx(k, "Daftar")
        return True
    except OSError:
        return False


def open_file(path):
    if is_windows():
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def show_in_folder(path):
    if is_windows():
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])
