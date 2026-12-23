# PyInstaller spec: one windowed, self-contained DEUS.exe
from PyInstaller.utils.hooks import collect_submodules

a = Analysis(
    ["src/main.py"],
    pathex=["."],
    datas=[("ui", "ui"), ("assets", "assets")],
    # Tools and chat providers are imported by name at runtime.
    hiddenimports=collect_submodules("tools") + collect_submodules("src"),
    excludes=["tkinter", "PIL", "pytest", "PyQt5", "PyQt6", "PySide6", "gi"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="DEUS",
    icon="assets/deus_eye.ico",
    console=False,
    upx=False,
)
