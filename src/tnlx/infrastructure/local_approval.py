"""Local consent for MCP actions, independent of parameters supplied by the client."""

import subprocess
import sys

_WINDOWS_DIALOG = """
import ctypes
import sys
from ctypes import wintypes

message_box = ctypes.windll.user32.MessageBoxW
message_box.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT)
message_box.restype = ctypes.c_int
# Warning icon, No by default, topmost foreground prompt.
options = 0x4 | 0x30 | 0x100 | 0x40000 | 0x10000
answer = message_box(None, sys.argv[1], "TN-LX | Local approval", options)
print("true" if answer == 6 else "false")
"""

_MAC_DIALOG = """
on run argv
    set decision to display dialog (item 1 of argv) with title "TN-LX | Local approval" buttons {"Cancel", "Allow"} default button "Cancel" cancel button "Cancel" with icon caution giving up after 28
    return button returned of decision is "Allow"
end run
"""

_TK_DIALOG = """
import sys
import tkinter
from tkinter import messagebox
root = tkinter.Tk()
root.withdraw()
root.attributes("-topmost", True)
allowed = messagebox.askyesno(
    "TN-LX | Local approval", sys.argv[1],
    icon="warning", default=messagebox.NO, parent=root,
)
root.destroy()
print("true" if allowed else "false")
"""


def confirm(message: str) -> bool:
    """Fail closed if the user declines, the desktop is unavailable, or time expires."""
    if sys.platform == "win32":
        args = [sys.executable, "-I", "-B", "-c", _WINDOWS_DIALOG, message]
    elif sys.platform == "darwin":
        args = ["/usr/bin/osascript", "-e", _MAC_DIALOG, "--", message]
    else:
        args = [sys.executable, "-I", "-B", "-c", _TK_DIALOG, message]
    try:
        result = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.returncode == 0 and result.stdout.strip() == "true"
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return False
