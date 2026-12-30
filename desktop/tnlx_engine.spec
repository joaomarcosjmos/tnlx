"""Build the native, console-mode sidecar expected by Tauri."""
from pathlib import Path
import os
import shutil
import subprocess

desktop = Path(SPECPATH)
src = desktop.parent / "src"
host = next(line.split(": ",1)[1] for line in subprocess.check_output(
    ["rustc","-vV"], text=True).splitlines() if line.startswith("host: "))
a = Analysis([str(src / "tnlx" / "desktop_bridge.py")], pathex=[str(src)],
             excludes=["tkinter","customtkinter","tnlx.main_window"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="tnlx-engine", console=True,
          strip=False, upx=False, codesign_identity=os.getenv("TNLX_MAC_ENGINE_IDENTITY"))
target = desktop / "src-tauri" / "binaries"
target.mkdir(parents=True,exist_ok=True)
binary = Path(exe.name)
shutil.copy2(binary, target / ("tnlx-engine-" + host + binary.suffix))
