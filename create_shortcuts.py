# -*- coding: utf-8 -*-
"""在当前目录的 StrataDeck*.exe 上创建桌面快捷方式（无任何写死的本机路径）。"""
import os
import sys
from pathlib import Path

try:
    import win32com.client
except ImportError:
    print("需要 pywin32：pip install pywin32")
    sys.exit(1)

base = Path(__file__).resolve().parent
exe = base / "StrataDeck_Portable.exe"
if not exe.is_file():
    exe = base / "StrataDeck.exe"
if not exe.is_file():
    print(f"找不到 StrataDeck*.exe（目录：{base}）")
    sys.exit(1)

desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
lnk = desktop / "Strata 模型管理器.lnk"

shell = win32com.client.Dispatch("WScript.Shell")
sc = shell.CreateShortcut(str(lnk))
sc.TargetPath = str(exe)
sc.Arguments = ""
sc.WorkingDirectory = str(base)
icon = base / "icon_ad.ico"
sc.IconLocation = str(icon) if icon.is_file() else f"{exe},0"
sc.Description = "Strata model launcher"
sc.Save()

check = shell.CreateShortcut(str(lnk))
print("Target:", check.TargetPath)
print("Icon  :", check.IconLocation)
print("Done  :", lnk)
