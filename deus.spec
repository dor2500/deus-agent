# PyInstaller spec: one windowed, self-contained DEUS.exe on Windows, DEUS.app on macOS
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

MAC = sys.platform == "darwin"

a = Analysis(
    ["src/main.py"],
    pathex=["."],
    binaries=collect_dynamic_libs("ctranslate2"),
    datas=[("ui", "ui"), ("assets", "assets")],
    # Tools and chat providers are imported by name at runtime.
    hiddenimports=collect_submodules("tools") + collect_submodules("src")
    + collect_submodules("native.mac" if MAC else "native.windows"),
    # av and onnxruntime are only needed for features DEUS does not use.
    excludes=["av", "onnx", "onnxruntime.quantization", "onnxruntime.transformers", "onnxruntime.tools", "soundfile", "phonemizer", "tkinter", "PIL", "pytest", "PyQt5", "PyQt6", "PySide6", "gi"],
)
pyz = PYZ(a.pure)
options = dict(name="DEUS", console=False, upx=False)
if not MAC:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, icon="assets/deus_eye.ico", **options)
else:
    version = re.search(r"V(\d+(?:\.\d+)+)<", Path("ui/index.html").read_text(encoding="utf-8"))[1]
    exe = EXE(pyz, a.scripts, exclude_binaries=True, target_arch="arm64", **options)
    BUNDLE(
        COLLECT(exe, a.binaries, a.datas, name="DEUS", upx=False),
        name="DEUS.app",
        icon="build/deus_eye.icns",
        bundle_identifier="io.github.dor2500.deus",
        version=version,
        info_plist={
            "CFBundleDisplayName": "DEUS",
            "CFBundleDevelopmentRegion": "he",
            "LSMinimumSystemVersion": "14.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            # The wake phrase has to be heard while another window covers DEUS.
            "NSAppSleepDisabled": True,
            # The interface is served to its own window from this computer.
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
            "NSMicrophoneUsageDescription": "דאוס מקשיב כדי לשמוע את הבקשות שלך ומתי קוראים לו.",
            "NSCameraUsageDescription": "דאוס מסתכל במצלמה רק כשביקשת, ורק אם הדלקת אותה בהגדרות.",
            "NSLocalNetworkUsageDescription": "דאוס מתחבר לאפליקציה בטלפון שלך, רק אם הדלקת את זה בהגדרות.",
            "NSDesktopFolderUsageDescription": "דאוס מחפש כאן קבצים שביקשת לפתוח.",
            "NSDocumentsFolderUsageDescription": "דאוס מחפש כאן קבצים שביקשת לפתוח.",
            "NSDownloadsFolderUsageDescription": "דאוס מחפש כאן קבצים שביקשת לפתוח.",
        },
    )
