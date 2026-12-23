# PyInstaller spec: one windowed, self-contained DEUS.exe
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

a = Analysis(
    ["src/main.py"],
    pathex=["."],
    binaries=collect_dynamic_libs("ctranslate2"),
    datas=[("ui", "ui"), ("assets", "assets")],
    # Tools and chat providers are imported by name at runtime.
    hiddenimports=collect_submodules("tools") + collect_submodules("src"),
    # av and onnxruntime are only needed for features DEUS does not use.
    excludes=["av", "onnx", "onnxruntime.quantization", "onnxruntime.transformers", "onnxruntime.tools", "soundfile", "phonemizer", "tkinter", "PIL", "pytest", "PyQt5", "PyQt6", "PySide6", "gi"],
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
